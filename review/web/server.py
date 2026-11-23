import argparse
import base64
import hmac
import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from review.report import catalog
from review.metrics import breakdown


def handler(root, token, recordings):
    class Dashboard(BaseHTTPRequestHandler):
        def do_GET(self):
            auth = self.headers.get("Authorization","")
            expected = "Basic " + base64.b64encode(("review:" + token).encode()).decode()
            if not hmac.compare_digest(auth.encode(),expected.encode()):
                self.send_response(401)
                self.send_header("WWW-Authenticate",'Basic realm="Kuansong review"')
                self.end_headers()
                return
            path = urlsplit(self.path).path
            reports,stats = catalog(root)
            if path == "/api/results":
                self.reply("application/json",json.dumps({"matches":reports,"strategies":stats,"breakdown":breakdown(reports)},ensure_ascii=False))
            elif path == "/field":
                body = []
                for file in sorted(recordings.glob("field-*.json")):
                    item = json.loads(file.read_text(encoding="utf-8"))
                    body.append(f"<h2>实战记录 {html.escape(file.stem)}</h2><p>{int(item['events'])} 条观察，{int(item['acknowledged'])} 次已确认发送</p>")
                    body.append("<table><tr><th>步骤</th><th>回合</th><th>动作</th><th>后续观察</th></tr>")
                    for step in item["steps"]:
                        body.append(f"<tr><td>{int(step['step'])}</td><td>{int(step['round'])}</td><td>{html.escape(step['action'])}</td><td>{html.escape(step['actual'])}</td></tr>")
                    body.append("</table>")
                self.reply("text/html",page("实战复盘","".join(body)))
            elif path == "/":
                matches = "".join(f'<li><a href="/match/{key}">{key}</a> · {value["status"]} · {len(value["steps"])} 步</li>'
                                  for key,value in reports.items())
                rows = "".join(f"<tr><td>{html.escape(name)}</td><td>{v['games']}</td><td>{v['first']}</td><td>{v['faults']}</td></tr>"
                               for name,v in stats.items())
                self.reply("text/html",page("宽松 · 对局复盘",f"<table><tr><th>策略</th><th>参赛席次</th><th>并列或独占第一</th><th>故障</th></tr>{rows}</table><h2>实验对局</h2><ul>{matches}</ul><a href='/field'>实战复盘</a>"))
            elif path.startswith("/match/") and path[7:] in reports:
                r = reports[path[7:]]
                rows = "".join(f"<tr><td>{s['index']}</td><td>{html.escape(s['seat'])}</td><td>{html.escape(s['action'])}</td><td>{html.escape(s['trace']['expected_text'])}</td><td>{s['actual']}</td></tr>" for s in r["steps"])
                self.reply("text/html",page("漫漫长夜",f"<p>种子 {r['seed']} · 得分 {html.escape(str(r['scores']))}</p><p>预期偏离步骤 {r['turning_points']}</p><table><tr><th>步</th><th>座位</th><th>动作</th><th>预期</th><th>观察</th></tr>{rows}</table>"))
            elif path == "/api/recordings":
                summaries = []
                for f in sorted(recordings.glob("*.json")):
                    item = json.loads(f.read_text(encoding="utf-8"))
                    summaries.append({k:int(item[k]) for k in ("events","decisions","acknowledged")})
                self.reply("application/json",json.dumps(summaries))
            else:
                self.send_error(404)

        def reply(self,kind,value):
            body = value.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type",kind+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Dashboard


def page(title,body):
    return f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title><style>body{{max-width:72em;margin:3em auto;font:16px system-ui}}td,th{{padding:.45em;text-align:left}}</style><main><a href="/">对局列表</a><h1>{title}</h1>{body}</main></html>'


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--results",type=Path,default=Path("results"))
    p.add_argument("--recordings",type=Path,default=Path("recordings"))
    p.add_argument("--bind",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8100)
    args=p.parse_args()
    token=os.environ.get("KUANSONG_REVIEW_PASSWORD")
    if not token:
        p.error("set KUANSONG_REVIEW_PASSWORD")
    ThreadingHTTPServer((args.bind,args.port),handler(args.results,token,args.recordings)).serve_forever()
