import os, re, time, secrets, hashlib, json
from urllib.parse import urlparse, parse_qs, urlencode, urljoin
from pathlib import Path
from typing import Optional
import httpx
from bs4 import BeautifulSoup, NavigableString, Tag
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from starlette.middleware.sessions import SessionMiddleware

BASE = "https://tdmmo.xyz/"
HOST = "tdmmo.xyz"
CATALOG = {"/","/index","/index.php","/movie","/movie.php","/list","/list.php","/search","/search.php","/filters","/filters.php","/s-earchcast","/s-earchcast.php","/faves","/faves.php"}
QUERY_POST = {"/search","/search.php","/filters","/filters.php","/list","/list.php","/s-earchcast","/s-earchcast.php"}
AUTH = {"/login","/login.php","/form-login","/captcha","/acts/api"}
IMAGE_HOSTS = {HOST,"vd1.findmylinkes.ir","rubifa.ir"}
APP_PASSWORD = os.getenv("APP_PASSWORD","123456")
MOBILE = os.getenv("FILMJU_MOBILE","09356050824")
PASSWORD = os.getenv("FILMJU_PASSWORD","")
CAPTCHA_RESPONSE = os.getenv("FILMJU_CAPTCHA_RESPONSE","")
DATA_DIR = Path(os.getenv("FILMJU_STATE_DIR","/var/data/filmju"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
COOKIE_FILE = DATA_DIR / "account.cookies"
PENDING_FILE = DATA_DIR / "pending.cookies"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SESSION_SECRET") or secrets.token_urlsafe(48),
                   same_site="strict", https_only=True, max_age=86400*14)

def path_of(route): return urlparse(route).path or "/"
def safe_route(href, auth=False):
    if not href or len(href)>8192 or re.search(r"[\x00-\x20\x7f\\]",href): return None
    p=urlparse(href)
    if p.scheme and p.scheme.lower() not in ("http","https"): return None
    if p.username or p.password: return None
    if p.hostname and p.hostname.lower()!=HOST: return None
    if p.port and p.port not in (80,443): return None
    path=p.path or "/"
    if not path.startswith("/"): path="/"+path
    if path not in (CATALOG | AUTH if auth else CATALOG): return None
    return path + (("?"+p.query) if p.query else "")
def esc(x): 
    import html
    return html.escape(str(x or ""), quote=True)
def client():
    return httpx.Client(timeout=httpx.Timeout(35,connect=12),follow_redirects=False,
        headers={"User-Agent":"Filmju Personal Python Client/1.0","Accept-Language":"fa,en;q=0.8"})
def request_remote(route, post=None, jar=None):
    route=safe_route(route,True)
    if route is None: raise RuntimeError("مسیر درخواست مجاز نیست.")
    jar=jar or COOKIE_FILE
    jar.touch(mode=0o600,exist_ok=True)
    with client() as c:
        for _ in range(6):
            cookies={}
            # Netscape cookie jar support
            try:
                for line in jar.read_text(errors="ignore").splitlines():
                    if line and not line.startswith("#"):
                        a=line.split("\\t")
                        if len(a)>=7: cookies[a[5]]=a[6]
            except OSError: pass
            url=urljoin(BASE,route.lstrip("/"))
            if post is None: r=c.get(url,cookies=cookies)
            else: r=c.post(url,data=post,cookies=cookies,headers={"Referer":urljoin(BASE,route.lstrip("/"))})
            # Persist response cookies in Netscape-compatible form
            for ck in r.cookies.jar:
                with jar.open("a") as f:
                    f.write(f"{ck.domain}\\t{'TRUE' if ck.domain_specified else 'FALSE'}\\t{ck.path}\\t{'TRUE' if ck.secure else 'FALSE'}\\t0\\t{ck.name}\\t{ck.value}\\n")
            os.chmod(jar,0o600)
            if 300<=r.status_code<400 and r.headers.get("location"):
                nxt=safe_route(urljoin(url,r.headers["location"]),True)
                if not nxt: raise RuntimeError("سایت اصلی به مسیر خارج از محدوده هدایت کرد.")
                route=nxt
                if r.status_code not in (307,308): post=None
                continue
            if r.status_code>=400: raise RuntimeError(f"پاسخ سایت اصلی: HTTP {r.status_code}")
            return {"body":r.text if "text" in r.headers.get("content-type","") or "html" in r.headers.get("content-type","") else r.content,
                    "route":route,"status":r.status_code,"content_type":r.headers.get("content-type","")}
    raise RuntimeError("تعداد تغییر مسیرهای سایت اصلی بیش از حد مجاز است.")
def authenticated(res):
    if path_of(res["route"]) in AUTH: return False
    s=BeautifulSoup(res["body"],"html.parser")
    return any(re.search(r"(^|/)(logout|logout\.php)([?#/]|$)",a.get("href",""),re.I) for a in s.select("a[href]"))
def login_page(res):
    s=BeautifulSoup(res["body"],"html.parser")
    return path_of(res["route"]) in AUTH or bool(s.select('form input[name="mobile"]') and s.select('form input[name="password"]'))
def captcha_image():
    for route in ("/login","/form-login"): request_remote(route,jar=PENDING_FILE)
    r=request_remote("/captcha",jar=PENDING_FILE)
    raw=r["body"]
    if isinstance(raw,str): raw=raw.encode()
    if len(raw)>500000 or not raw.startswith((b"\x89PNG",b"\xff\xd8",b"GIF8")): raise RuntimeError("تصویر سوال امنیتی دریافت نشد.")
    import base64
    mime="image/png" if raw.startswith(b"\x89PNG") else "image/jpeg" if raw.startswith(b"\xff\xd8") else "image/gif"
    return "data:"+mime+";base64,"+base64.b64encode(raw).decode()
def safe_html(raw, route):
    soup=BeautifulSoup(raw,"html.parser")
    root=soup.body or soup
    allowed=set("div section article main aside header footer nav span p h1 h2 h3 h4 h5 h6 b strong i em small s u ul ol li table thead tbody tfoot tr th td caption label fieldset legend details summary dl dt dd blockquote pre code center figure figcaption br hr a img form input select textarea button option optgroup".split())
    out=[]
    def walk(n, in_form=False):
        if isinstance(n,NavigableString): return esc(str(n))
        if not isinstance(n,Tag): return ""
        tag=n.name.lower()
        if tag in {"script","style","link","meta","base","iframe","frame","object","embed","svg","noscript","template","audio","video","source"}: return ""
        cl=(n.get("class") or [])
        if re.search(r"(DrMenu\\S*|HToolBat|toolbar|account|profile|user[-_](info|menu|profile))"," ".join([n.get("id","")]+cl),re.I): return ""
        attrs=""
        safe_classes=[x for x in cl if re.fullmatch(r"[A-Za-z0-9_-]{1,60}",x)]
        if safe_classes: attrs+=' class="'+esc(" ".join(safe_classes))+'"'
        if tag=="a":
            href=(n.get("href") or "").strip()
            if re.search(r"/(logout|login|buy-acc|tikets|signup|account|profile)([./?#]|$)",href,re.I): return ""
            dest=safe_route(href)
            if dest: return f'<a{attrs} href="/?r={esc(dest)}">'+''.join(walk(c,in_form) for c in n.children)+'</a>'
            return ''.join(walk(c,in_form) for c in n.children)
        if tag=="img":
            src=n.get("src") or n.get("data-src") or ""
            p=urlparse(urljoin(BASE,src))
            if p.hostname not in IMAGE_HOSTS or p.scheme not in ("http","https"): return ""
            return f'<img{attrs} src="{esc(p.geturl())}" alt="{esc(n.get("alt",""))}" loading="lazy" referrerpolicy="no-referrer">'
        if tag=="form":
            dest=safe_route(n.get("action") or route)
            method="post" if n.get("method","get").lower()=="post" else "get"
            if not dest or (method=="post" and path_of(dest) not in QUERY_POST): return ""
            inner=f'<input type="hidden" name="r" value="{esc(dest)}">'
            if method=="post": inner+=f'<input type="hidden" name="_csrf" value="{esc(CSRF_PLACEHOLDER)}">'
            return f'<form method="{method}" action="/">'+inner+''.join(walk(c,True) for c in n.children)+'</form>'
        if tag in {"input","select","textarea","button"}:
            if not in_form:return ""
            name=n.get("name","")
            if name and (not re.fullmatch(r"[A-Za-z0-9_-]{1,80}(\\[\\])?",name) or name in {"r","_csrf","mobile","password","captcha","logout"}): return ""
            at=f' name="{esc(name)}"' if name else ""
            for k in ("type","value","placeholder","min","max","step","maxlength"):
                if n.has_attr(k): at+=f' {k}="{esc(n.get(k))}"'
            if tag=="input": return f"<input{at}>"
            return f"<{tag}{at}>"+''.join(walk(c,True) for c in n.children)+f"</{tag}>"
        if tag in {"option","optgroup"} and in_form:
            at="".join(f' {k}="{esc(n.get(k))}"' for k in ("value","label") if n.has_attr(k))
            return f"<{tag}{at}>"+''.join(walk(c,True) for c in n.children)+f"</{tag}>"
        if tag not in allowed:return ''.join(walk(c,in_form) for c in n.children)
        return f"<{tag}{attrs}>"+''.join(walk(c,in_form) for c in n.children)+f"</{tag}>"
    global CSRF_PLACEHOLDER
    CSRF_PLACEHOLDER="__CSRF__"
    return ''.join(walk(x) for x in root.children).replace("__CSRF__", "{csrf}")
def shell(body,title="فری فیلم",error=""):
    return f"""<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#101722;color:#edf1f7;font:16px Tahoma,Arial;line-height:1.9}}header{{background:#192333;padding:12px 4%;display:flex;gap:22px;align-items:center;flex-wrap:wrap}}a{{color:#e9c46a}}main{{max-width:1100px;margin:24px auto;padding:0 16px}}.brand{{font-size:23px;font-weight:bold;text-decoration:none}}nav{{display:flex;gap:12px;flex-wrap:wrap}}form,.panel{{background:#1b2737;padding:18px;border-radius:12px;margin:12px 0}}input,button,textarea{{font:inherit;padding:10px;border-radius:8px;border:1px solid #536174;background:#111b29;color:#fff;max-width:100%}}button{{background:#c9a653;color:#111;font-weight:bold;cursor:pointer}}label{{display:block;margin:10px 0}}.error{{background:#512d34;padding:12px;border-radius:8px}}img{{max-width:100%;height:auto}}.login{{max-width:440px;margin:7vh auto}}.login input{{width:100%}}.content img{{max-height:420px;object-fit:contain}}
</style><header><a class="brand" href="/">فری فیلم</a><nav><a href="/?r=/">ویترین</a><a href="/?r=/list?t=movie&d=A">سینمایی</a><a href="/?r=/list?t=serie&d=A">سریال</a><a href="/?r=/filters">فیلترها</a><a href="/?r=/faves?t=movie">نشان‌ها</a></nav></header><main>{('<div class="error">'+esc(error)+'</div>') if error else ''}{body}</main></html>"""
def require_admin(request):
    return bool(APP_PASSWORD) and request.session.get("admin") is True
@app.get("/",response_class=HTMLResponse)
async def home(request:Request):
    if not APP_PASSWORD: return shell('<div class="panel">برای امنیت، متغیر محیطی APP_PASSWORD را در Render تنظیم کنید.</div>')
    if not require_admin(request):
        return shell('<div class="login"><h1>ورود مدیر</h1><form method="post" action="/admin"><label>رمز اختصاصی<input type="password" name="password" required></label><button>ورود</button></form></div>')
    return await catalog(request)
@app.post("/admin")
async def admin(request:Request):
    data=await request.form()
    import hmac
    if hmac.compare_digest(str(data.get("password","")),APP_PASSWORD):
        request.session.clear(); request.session["admin"]=True
        return RedirectResponse("/",303)
    return shell('<div class="panel">رمز ورود اشتباه است.</div>')
@app.post("/logout")
async def logout(request:Request):
    request.session.clear(); return RedirectResponse("/",303)
async def catalog(request:Request):
    if not require_admin(request): return RedirectResponse("/",303)
    data=await request.form() if request.method=="POST" else {}
    route=safe_route(str(data.get("r") or request.query_params.get("r") or "/"))
    if not route:return shell("مسیر پشتیبانی نمی‌شود.",error="درخواست نامعتبر")
    if request.method=="POST":
        if data.get("_csrf") != request.session.get("csrf"): return shell("",error="درخواست نامعتبر است؛ صفحه را تازه کنید.")
        if data.get("_login"):
            return shell("",error="ابتدا اطلاعات ورود حساب Filmju را در تنظیمات محیطی Render وارد کنید.")
    if "csrf" not in request.session: request.session["csrf"]=secrets.token_urlsafe(32)
    try:
        if not COOKIE_FILE.exists():
            if not MOBILE or not PASSWORD: 
                return shell('<div class="panel"><h2>تنظیم ورود Filmju</h2><p>متغیرهای FILMJU_MOBILE و FILMJU_PASSWORD را در Render تنظیم کنید.</p></div>')
            if not PENDING_FILE.exists(): cap=captcha_image()
            else: cap=captcha_image()
            return shell(f'<div class="login"><h1>تأیید ورود Filmju</h1><form method="post"><input type="hidden" name="_csrf" value="{esc(request.session["csrf"])}"><input type="hidden" name="r" value="{esc(route)}"><label>پاسخ سوال امنیتی<input name="captcha" required></label><button name="_login" value="1">ورود</button></form><img src="{cap}"></div>')
        res=request_remote(route)
        if login_page(res):
            COOKIE_FILE.unlink(missing_ok=True)
            return shell('<div class="panel">نشست Filmju منقضی شده است. ورود مجدد لازم است.</div>')
        body=safe_html(res["body"],res["route"])
        body=body.replace('value="{csrf}"',f'value="{esc(request.session["csrf"])}"')
        return shell('<div class="content">'+(body or '<p>محتوایی برای نمایش پیدا نشد.</p>')+'</div>',title=route)
    except Exception as ex:
        return shell("",error=str(ex))
@app.get("/health")
async def health(): return {"status":"ok"}
