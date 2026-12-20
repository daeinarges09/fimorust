use axum::{extract::{Query, State}, response::{Html, IntoResponse, Redirect}, routing::{get, post}, Form, Router};
use base64::{engine::general_purpose::STANDARD, Engine};
use reqwest::{Client, cookie::Jar};
use serde::Deserialize;
use std::{env, net::SocketAddr, sync::{Arc, Mutex}};
use url::Url;

const BASE: &str = "https://tdmmo.xyz/";
const ALLOWED: &[&str] = &["/", "/index", "/index.php", "/movie", "/movie.php", "/list", "/list.php", "/search", "/search.php", "/filters", "/filters.php", "/s-earchcast", "/s-earchcast.php", "/faves", "/faves.php"];

#[derive(Clone)]
struct AppState {
    client: Client,
    jar: Arc<Jar>,
    mobile: String,
    password: String,
    captcha_response: String,
    captcha: Arc<Mutex<Option<(String, Vec<u8>)>>>,
    active: Arc<Mutex<bool>>,
}

#[derive(Deserialize, Default)]
struct PageQuery { r: Option<String>, q: Option<String> }
#[derive(Deserialize)]
struct LoginForm { mobile: String, password: String, captcha: String, r: Option<String> }

fn esc(s: &str) -> String { s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;").replace('\'', "&#39;") }
fn safe_route(raw: Option<&str>) -> String {
    let candidate = raw.unwrap_or("/");
    let parsed = match Url::parse(&format!("{}{}", BASE, candidate.trim_start_matches('/'))) { Ok(v) => v, Err(_) => return "/".into() };
    if parsed.host_str() != Some("tdmmo.xyz") { return "/".into(); }
    let path = parsed.path();
    if !ALLOWED.contains(&path) { return "/".into(); }
    let query = parsed.query().map(|q| format!("?{}", q)).unwrap_or_default();
    format!("{}{}", path, query)
}
async fn remote_get(st: &AppState, route: &str) -> Result<String, String> {
    let url = format!("{}{}", BASE, route.trim_start_matches('/'));
    st.client.get(url).send().await.map_err(|_| "ارتباط با سایت اصلی برقرار نشد".to_string())?
        .error_for_status().map_err(|e| format!("پاسخ سایت اصلی ناموفق بود: {}", e))?
        .text().await.map_err(|_| "خواندن پاسخ سایت اصلی ناموفق بود".to_string())
}
async fn get_captcha(st: &AppState) -> Result<(String, String), String> {
    let _ = st.client.get(format!("{}login", BASE)).send().await;
    let _ = st.client.get(format!("{}form-login", BASE)).send().await;
    let res = st.client.get(format!("{}captcha", BASE)).send().await.map_err(|_| "دریافت سوال امنیتی ناموفق بود".to_string())?;
    let mime = res.headers().get(reqwest::header::CONTENT_TYPE).and_then(|v| v.to_str().ok()).unwrap_or("image/png").split(';').next().unwrap_or("image/png").to_string();
    if !["image/png", "image/jpeg", "image/gif"].contains(&mime.as_str()) { return Err("نوع تصویر سوال امنیتی معتبر نیست".into()); }
    let bytes = res.bytes().await.map_err(|_| "خواندن تصویر سوال امنیتی ناموفق بود".to_string())?.to_vec();
    if bytes.is_empty() || bytes.len() > 500_000 { return Err("تصویر سوال امنیتی معتبر نیست".into()); }
    let data = format!("data:{};base64,{}", mime, STANDARD.encode(&bytes));
    *st.captcha.lock().unwrap() = Some((mime, bytes));
    Ok((data, String::new()))
}
fn shell(title: &str, body: &str) -> Html<String> {
    Html(format!(r#"<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{} | فری فیلم</title><style>
    :root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{margin:0;background:#101116;color:#f0f1f3;font:14px/1.8 Tahoma,Arial,sans-serif}}header{{background:#171922;border-bottom:1px solid #30333e;padding:16px 24px}}header a{{color:#f2ce7c;font-size:22px;font-weight:bold;text-decoration:none}}main{{max-width:1250px;margin:25px auto;padding:0 18px}}a{{color:#f2ce7c}}.panel{{background:#1a1c24;border:1px solid #30333e;border-radius:14px;padding:22px;margin:14px 0}}input,button{{font:inherit;border:1px solid #404452;border-radius:8px;padding:10px;background:#242733;color:white;max-width:100%}}button{{background:#f2ce7c;color:#17140c;font-weight:bold;cursor:pointer}}label{{display:block;margin:12px 0}}label input{{display:block;width:100%;margin-top:5px}}.error{{background:#40282d;padding:12px;border-radius:9px;color:#ffd1d1}}.catalog{{overflow-wrap:anywhere}}.catalog img{{max-width:100%;height:auto}}.catalog a{{color:#f2ce7c}}.catalog table{{border-collapse:collapse;max-width:100%}}.catalog td,.catalog th{{border:1px solid #444;padding:8px}}.catalog .movie_item{{display:inline-block;vertical-align:top;width:160px;margin:8px;background:#1a1c24;border-radius:10px;overflow:hidden}}.catalog .movie_item img{{width:100%}}@media(max-width:600px){{main{{padding:0 10px}}}}
    </style></head><body><header><a href="/">فری فیلم</a></header><main>{}</main></body></html>"#, esc(title), body))
}
async fn index(State(st): State<AppState>, Query(q): Query<PageQuery>) -> impl IntoResponse {
    let route = safe_route(form.r.as_deref());
    if !*st.active.lock().unwrap() {
        let (captcha, err) = match get_captcha(&st).await { Ok(v) => (v.0, String::new()), Err(e) => (String::new(), e) };
        let img = if captcha.is_empty() { String::new() } else { format!("<img alt=\"سوال امنیتی\" src=\"{}\" style=\"display:block;margin:10px 0;max-width:100%\">", captcha) };
        let msg = if err.is_empty() { String::new() } else { format!("<p class=\"error\">{}</p>", esc(&err)) };
        let body = format!("<section class=\"panel\"><h1>ورود به حساب</h1>{}<form method=\"post\" action=\"/login\"><label>شماره موبایل<input name=\"mobile\" type=\"tel\" required value=\"{}\"></label><label>رمز عبور<input name=\"password\" type=\"password\" required></label><label>پاسخ سوال امنیتی{}<input name=\"captcha\" inputmode=\"numeric\" required></label><input type=\"hidden\" name=\"r\" value=\"{}\"><button>ورود و ادامه</button></form><p>اطلاعات ورود را در متغیرهای محیطی Render نیز می‌توانید تنظیم کنید.</p></section>", msg, esc(&st.mobile), img, esc(&route));
        return shell("ورود", &body);
    }
    match remote_get(&st, &route).await {
        Ok(html) => {
            // Remove executable/embedded content before displaying remote HTML.
            let cleaned = ammonia::Builder::default().url_relative(ammonia::UrlRelative::RewriteWithBase(Url::parse(BASE).unwrap())).clean(&html).to_string();
            let body = format!("<nav class=\"panel\"><a href=\"/?r=%2F\">ویترین</a>　<a href=\"/?r=%2Flist%3Ft%3Dmovie%26d%3DA\">سینمایی</a>　<a href=\"/?r=%2Flist%3Ft%3Dserie%26d%3DA\">سریال</a>　<a href=\"/?r=%2Ffilters\">فیلترها</a>　<a href=\"/?r=%2Fs-earchcast%3Ft%3Dlist\">بازیگران</a></nav><section class=\"catalog panel\">{}</section>", cleaned);
            shell("فری فیلم", &body)
        }, Err(e) => shell("خطا", &format!("<p class=\"error\">{}</p>", esc(&e)))
    }
}
async fn login(State(st): State<AppState>, Form(form): Form<LoginForm>) -> impl IntoResponse {
    let mobile = if st.mobile.is_empty() { form.mobile } else { st.mobile.clone() };
    let password = if st.password.is_empty() { form.password } else { st.password.clone() };
    let answer = if st.captcha_response.is_empty() { form.captcha } else { st.captcha_response.clone() };
    let result = st.client.post(format!("{}login", BASE)).form(&[("mobile", mobile.as_str()), ("password", password.as_str()), ("captcha", answer.as_str()), ("submit", "")]).send().await;
    match result {
        Ok(_) => match remote_get(&st, "/").await {
            Ok(home) if home.to_lowercase().contains("logout") => { *st.active.lock().unwrap() = true; Redirect::to(&format!("/?r={}", url::form_urlencoded::byte_serialize(safe_route(form.r.as_deref()).as_bytes()).collect::<String>())).into_response() },
            _ => shell("ورود ناموفق", "<p class=\"error\">ورود تأیید نشد. اطلاعات و پاسخ سوال امنیتی را بررسی کنید.</p><a href=\"/\">تلاش دوباره</a>").into_response()
        },
        Err(_) => shell("خطا", "<p class=\"error\">ارتباط با سایت اصلی برقرار نشد.</p><a href=\"/\">بازگشت</a>").into_response()
    }
}
#[tokio::main]
async fn main() {
    let jar = Arc::new(Jar::default());
    let client = Client::builder().cookie_provider(jar.clone()).user_agent("Filmju Rust Render Client/1.0").timeout(std::time::Duration::from_secs(35)).build().expect("http client");
    let state = AppState { client, jar, mobile: env::var("FILMJU_MOBILE").unwrap_or_default(), password: env::var("FILMJU_PASSWORD").unwrap_or_default(), captcha_response: env::var("FILMJU_CAPTCHA_RESPONSE").unwrap_or_default(), captcha: Arc::new(Mutex::new(None)), active: Arc::new(Mutex::new(false)) };
    let app = Router::new().route("/", get(index)).route("/login", post(login)).with_state(state);
    let port: u16 = env::var("PORT").ok().and_then(|v| v.parse().ok()).unwrap_or(10000);
    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    let listener = tokio::net::TcpListener::bind(addr).await.expect("bind");
    println!("Listening on {}", addr);
    axum::serve(listener, app).await.expect("server");
}
