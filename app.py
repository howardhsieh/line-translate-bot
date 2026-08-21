#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LINE 中文 ↔ 印尼文 雙向翻譯機器人
--------------------------------------------------
收到中文 -> 自動翻成印尼文貼回群組
收到印尼文 -> 自動翻成中文貼回群組

使用免費的 Google 翻譯（deep-translator，不需 API 金鑰）。
適合家庭群組這種小流量使用。
"""

import os
import re
import logging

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

# 從雲端的環境變數讀取金鑰（之後在 Render 後台設定，不要寫死在程式裡）
CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")

app = Flask(__name__)
configuration = Configuration(access_token=CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(CHANNEL_SECRET)

# 是否含有中文（CJK）字元
CJK_PATTERN = re.compile(r"[一-鿿]")


def has_chinese(text: str) -> bool:
    return bool(CJK_PATTERN.search(text))


def translate(text: str) -> str:
    """
    判斷語言並翻譯：
      含中文字 -> 翻成印尼文
      否則      -> 翻成中文（繁體）
    """
    text = text.strip()
    if not text:
        return ""

    try:
        if has_chinese(text):
            result = GoogleTranslator(source="zh-TW", target="id").translate(text)
            flag = "🇮🇩"
        else:
            result = GoogleTranslator(source="auto", target="zh-TW").translate(text)
            flag = "🇹🇼"
        return f"{flag} {result}"
    except Exception as e:
        logger.exception("翻譯失敗")
        return ""


@app.route("/", methods=["GET"])
def health():
    # 給雲端 / 監控用的健康檢查頁
    return "LINE translate bot is running.", 200


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        logger.warning("簽章驗證失敗，請檢查 CHANNEL_SECRET")
        abort(400)
    return "OK"


@handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event):
    incoming = event.message.text
    translated = translate(incoming)
    if not translated:
        return  # 翻譯失敗或空白就不回，避免洗版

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
