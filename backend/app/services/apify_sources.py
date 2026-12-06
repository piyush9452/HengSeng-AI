"""Social source definitions executed through Apify's official Cheerio Scraper.

Each source builds an actor input (start URLs + a page function that runs on
Apify's infrastructure) and a normalizer that maps dataset items to our
``NormalizedPost`` shape. Only publicly accessible pages are requested:

* LIHKG    (HKEX) - public thread search JSON endpoint, thread titles.
* Telegram (HKEX + KRX) - public channel web previews at t.me/s/<channel>.
* Naver Finance discussion board (KRX) - public per-stock board listing.

No login, private groups, or access-controlled content is touched, and
request concurrency is kept low (see ``_base_input``) to respect platforms.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from app.utils.text import clean_text, safe_int
from app.utils.timeutils import to_utc_naive


@dataclass
class NormalizedPost:
    platform: str
    external_id: str | None
    author: str | None
    text: str
    url: str | None
    posted_at: datetime
    likes: int = 0
    reposts: int = 0
    replies: int = 0
    views: int = 0
    follower_count: int | None = None
    hinted_ticker: str | None = None  # set when the source is ticker-specific (e.g. Naver board)
    raw: dict = field(default_factory=dict)


def _base_input(start_urls: list[dict], page_function: str, max_pages: int) -> dict:
    return {
        "startUrls": start_urls,
        "pageFunction": page_function,
        "maxRequestsPerCrawl": max_pages,
        "maxConcurrency": 2,
        "maxRequestRetries": 2,
        "additionalMimeTypes": ["application/json"],
        "proxyConfiguration": {"useApifyProxy": True},
        "ignoreSslErrors": False,
    }


# --------------------------------------------------------------------- LIHKG
LIHKG_PAGE_FUNCTION = r"""
async function pageFunction(context) {
  const { json, request } = context;
  const items = (json && json.response && json.response.items) || [];
  return items.map(t => ({
    platform: 'lihkg', thread_id: String(t.thread_id), title: t.title,
    author: t.user_nickname, create_time: t.create_time, like_count: t.like_count,
    dislike_count: t.dislike_count, no_of_reply: t.no_of_reply,
    url: 'https://lihkg.com/thread/' + t.thread_id, query: request.userData.query,
    ticker: request.userData.ticker,
  }));
}
"""


def lihkg_input(assets: list[dict]) -> dict:
    urls = []
    for a in assets:
        q = a["name_local"]
        urls.append({
            "url": f"https://lihkg.com/api_v2/thread/search?q={quote(q)}&page=1&count=50&sort=desc_create_time&type=now",
            "userData": {"query": q, "ticker": a["ticker"]},
        })
    return _base_input(urls, LIHKG_PAGE_FUNCTION, max_pages=len(urls) * 2)


def normalize_lihkg(item: dict) -> NormalizedPost | None:
    ts = to_utc_naive(item.get("create_time"))
    text = clean_text(item.get("title"))
    if not ts or not text:
        return None
    return NormalizedPost(
        platform="lihkg", external_id=item.get("thread_id"), author=item.get("author"), text=text,
        url=item.get("url"), posted_at=ts, likes=safe_int(item.get("like_count")),
        replies=safe_int(item.get("no_of_reply")), hinted_ticker=item.get("ticker"), raw=item,
    )


# ------------------------------------------------------------------ Telegram
TELEGRAM_PAGE_FUNCTION = r"""
async function pageFunction(context) {
  const { $, request, enqueueRequest } = context;
  const depth = request.userData.depth || 0;
  let subscribers = null;
  $('.tgme_channel_info_counter').each((i, el) => {
    if ($(el).find('.counter_type').text().trim().startsWith('subscriber')) {
      subscribers = $(el).find('.counter_value').text().trim();
    }
  });
  const out = [];
  let minId = null;
  $('.tgme_widget_message').each((i, el) => {
    const m = $(el);
    const post = m.attr('data-post');
    const text = m.find('.tgme_widget_message_text').text();
    if (!post || !text) return;
    const id = parseInt(post.split('/')[1], 10);
    if (minId === null || id < minId) minId = id;
    out.push({
      platform: 'telegram', post_id: post, channel: request.userData.channel,
      author: m.find('.tgme_widget_message_owner_name').text().trim() || request.userData.channel,
      text, views: m.find('.tgme_widget_message_views').first().text().trim(),
      datetime: m.find('time').attr('datetime'), url: 'https://t.me/' + post,
      subscribers,
    });
  });
  // Page back until the oldest post on this page is older than the lookback cutoff.
  const times = out.map(o => o.datetime).filter(Boolean).sort();
  const reachedCutoff = times.length && request.userData.cutoff && times[0] < request.userData.cutoff;
  if (minId && !reachedCutoff && depth < request.userData.maxDepth) {
    await enqueueRequest({
      url: 'https://t.me/s/' + request.userData.channel + '?before=' + minId,
      userData: { ...request.userData, depth: depth + 1 },
    });
  }
  return out;
}
"""


def telegram_input(channels: list[str], cutoff_iso: str | None = None, max_depth: int = 30) -> dict:
    """Each page holds ~20 posts; paging stops at ``cutoff_iso`` (UTC ISO) or ``max_depth`` pages."""
    urls = [{"url": f"https://t.me/s/{c}",
             "userData": {"channel": c, "depth": 0, "maxDepth": max_depth, "cutoff": cutoff_iso}}
            for c in channels]
    return _base_input(urls, TELEGRAM_PAGE_FUNCTION, max_pages=len(urls) * (max_depth + 1))


def normalize_telegram(item: dict) -> NormalizedPost | None:
    ts = to_utc_naive(item.get("datetime"))
    text = clean_text(item.get("text"))
    if not ts or not text:
        return None
    return NormalizedPost(
        platform="telegram", external_id=item.get("post_id"), author=item.get("author"), text=text,
        url=item.get("url"), posted_at=ts, views=safe_int(item.get("views")),
        follower_count=safe_int(item.get("subscribers"), default=0) or None, raw=item,
    )


# --------------------------------------------------------------------- Naver
NAVER_PAGE_FUNCTION = r"""
async function pageFunction(context) {
  const { $, request } = context;
  const out = [];
  $('table.type2 tbody tr').each((i, el) => {
    const td = $(el).find('td');
    if (td.length < 6) return;
    const a = $(td[1]).find('a');
    const title = (a.attr('title') || a.text() || '').trim();
    if (!title) return;
    const href = a.attr('href') || '';
    const nid = (href.match(/nid=(\d+)/) || [])[1] || null;
    out.push({
      platform: 'naver', nid, title, date: $(td[0]).text().trim(),
      author: $(td[2]).text().trim(), views: $(td[3]).text().trim(),
      likes: $(td[4]).text().trim(), dislikes: $(td[5]).text().trim(),
      url: href ? 'https://finance.naver.com' + href : request.url,
      ticker: request.userData.ticker,
    });
  });
  return out;
}
"""

_KST = ZoneInfo("Asia/Seoul")


def naver_input(assets: list[dict], pages: int = 5) -> dict:
    urls = [
        {"url": f"https://finance.naver.com/item/board.naver?code={a['local_code']}&page={p}",
         "userData": {"ticker": a["ticker"]}}
        for a in assets for p in range(1, pages + 1)
    ]
    return _base_input(urls, NAVER_PAGE_FUNCTION, max_pages=len(urls))


def normalize_naver(item: dict) -> NormalizedPost | None:
    raw_date = (item.get("date") or "").strip()
    try:
        local = datetime.strptime(raw_date, "%Y.%m.%d %H:%M").replace(tzinfo=_KST)
    except ValueError:
        return None
    text = clean_text(item.get("title"))
    if not text:
        return None
    return NormalizedPost(
        platform="naver", external_id=item.get("nid"), author=item.get("author"), text=text,
        url=item.get("url"), posted_at=to_utc_naive(local), views=safe_int(item.get("views")),
        likes=safe_int(item.get("likes")), hinted_ticker=item.get("ticker"), raw=item,
    )


NORMALIZERS = {"lihkg": normalize_lihkg, "telegram": normalize_telegram, "naver": normalize_naver}
