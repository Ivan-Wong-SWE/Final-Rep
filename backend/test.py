# import urllib.error
# import urllib.request

# BASE_URL = "http://127.0.0.1:8001/__test/rate-limit"
# ORIGINS = [
#     "http://127.0.0.1:8002",   # Configured origin
#     "https://outside.example",  # Unconfigured origin
# ]

# for origin in ORIGINS:
#     req = urllib.request.Request(BASE_URL, headers={"Origin": origin})
#     try:
#         with urllib.request.urlopen(req) as resp:
#             headers = dict(resp.headers)
#             print(f"Origin: {origin}")
#             print("  Status:", resp.status)
#             print("  Access-Control-Allow-Origin:", headers.get("Access-Control-Allow-Origin"))
#             print("  Access-Control-Allow-Credentials:", headers.get("Access-Control-Allow-Credentials"))
#             print("  Vary:", headers.get("Vary"))
#     except urllib.error.HTTPError as exc:
#         print(f"Origin: {origin} -> HTTP {exc.code}")

# from playwright.sync_api import sync_playwright

# with sync_playwright() as p:
#     browser = p.chromium.launch()
#     context = browser.new_context()
#     context.tracing.start(screenshots=True, snapshots=True)

#     page = context.new_page()
#     page.goto("http://127.0.0.1:8002/", wait_until="domcontentloaded")

#     result = page.evaluate("""async () => {
#         const res = await fetch("http://127.0.0.1:8001/__test/rate-limit", {
#             credentials: "include"
#         });
#         return {
#             status: res.status,
#             acao: res.headers.get("access-control-allow-origin"),
#             acac: res.headers.get("access-control-allow-credentials"),
#             vary: res.headers.get("vary"),
#         };
#     }""")
#     print(result)

#     context.tracing.stop(path="cors-trace.zip")
#     browser.close()

import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8001"
PATHS = ["/docs", "/redoc", "/openapi.json"]

for path in PATHS:
    url = f"{BASE}{path}"
    try:
        with urllib.request.urlopen(url) as resp:
            print(f"{path} -> {resp.status}")
    except urllib.error.HTTPError as exc:
        print(f"{path} -> {exc.code}")