import json
import logging
from urllib.request import Request, urlopen


def alert(reason, webhook=None):
    logging.error("%s", reason)
    if webhook:
        request = Request(webhook, data=json.dumps({"text":reason}).encode(),
                          headers={"Content-Type":"application/json"}, method="POST")
        try:
            with urlopen(request, timeout=5):
                pass
        except OSError:
            logging.error("告警渠道暂时不可用")
