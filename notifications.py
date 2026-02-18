"""
Expo Push Notification helper.
Sends notifications via the Expo Push API (no extra SDK needed — plain HTTP).
"""
import httpx

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


def send_push(token: str, title: str, body: str, data: dict = None, channel_id: str = "default"):
    """
    Fire-and-forget push notification.  Silently ignores errors so a
    missing/stale token never breaks the main request.
    """
    if not token or not token.startswith("ExponentPushToken"):
        return
    payload = {
        "to": token,
        "title": title,
        "body": body,
        "sound": "default",
        "channelId": channel_id,   # Android notification channel
        "priority": "high",
        "data": data or {},
    }
    try:
        httpx.post(EXPO_PUSH_URL, json=payload, timeout=5)
    except Exception:
        pass
