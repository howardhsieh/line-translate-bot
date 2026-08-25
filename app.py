#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LINE Chinese <-> Indonesian translation bot (Gemini edition).

主翻譯引擎: Google Gemini AI(懂口語、懂上下文,品質好)
備援引擎:   Google 翻譯(Gemini 額度用完或出錯時自動切換)
"""

import os
import re
import logging

import requests
from flask import Flask, request, abort
from deep_translator import GoogleTranslator

from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("line-translate-bot")

CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    + GEMINI_MODEL + ":generateContent"
)

app = Flask(__name__)
configuration = Configuration(access_token=CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(CHANNEL_SECRET)

CJK_PATTERN = re.compile(r"[一-鿿]")


def has_chinese(text):
    return bool(CJK_PATTERN.search(text))


def translate_gemini(text, to_chinese):
    if not GEMINI_API_KEY:
        raise RuntimeError("no gemini key")
    if to_chinese:
        instruction = (
            "你是家庭群組裡的翻譯。把下面這句印尼文翻成自然、口語的台灣繁體中文。"
            "只輸出翻譯結果,不要任何解釋或標點以外的內容。"
        )
    else:
        instruction = (
            "You are a translator in a family group chat. Translate the following "
            "Traditional Chinese message into natural, colloquial Indonesian. "
            "Output only the translation, nothing else."
        )
    payload = {
        "contents": [{"parts": [{"text": instruction + "\n\n" + text}]}],
        "generationConfig": {
            "temperature": 0.2,
            "thinkingConfig": {"thinkingLevel": "low"},
        },
    }
    last_error = None
    for attempt in range(2):  # 逾時自動重試一次
        try:
            resp = requests.post(
                GEMINI_URL,
                params={"key": GEMINI_API_KEY},
                json=payload,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            parts = data["candidates"][0]["content"]["parts"]
            texts = [p.get("text", "") for p in parts if p.get("text")]
            result = "".join(texts).strip()
            if result:
                return result
            raise RuntimeError("empty gemini response")
        except Exception as e:
            last_error = e
            logger.warning("gemini attempt %d failed: %s", attempt + 1, e)
    raise last_error


GARBAGE_MARKERS = ("That's an error", "Error 500", "Please try again later")


def translate_google(text, to_chinese):
    if to_chinese:
        result = GoogleTranslator(source="auto", target="zh-TW").translate(text)
    else:
        result = GoogleTranslator(source="zh-TW", target="id").translate(text)
    # Google 偶爾會把自己的錯誤頁當翻譯結果吐回來,擋掉
    if result and any(m in result for m in GARBAGE_MARKERS):
        raise RuntimeError("google returned an error page")
    return result


def translate(text):
    text = text.strip()
    if not text:
        return ""
    to_chinese = not has_chinese(text)
    flag = "\U0001F1F9\U0001F1FC" if to_chinese else "\U0001F1EE\U0001F1E9"
    try:
        return flag + " " + translate_gemini(text, to_chinese)
    except Exception:
        logger.exception("gemini failed, falling back to google translate")
    try:
        return flag + " " + translate_google(text, to_chinese)
    except Exception:
        logger.exception("google fallback also failed")
        return ""


@app.route("/", methods=["GET"])
def health():
    return "LINE translate bot is running.", 200


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        logger.warning("invalid signature")
        abort(400)
    return "OK"


@handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event):
    translated = translate(event.message.text)
    if not translated:
        return
    with ApiClient(configuration) as api_client:
        line_api = MessagingApi(api_client)
        line_api.reply_message(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(text=translated)],
            )
        )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port)
