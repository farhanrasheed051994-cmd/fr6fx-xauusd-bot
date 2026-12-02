import os
import re
import json
import time
import shutil
import subprocess
import html
from datetime import datetime, timezone
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from config import load_env, scrub_secrets

load_env()

from seo_engine import build_seo_package
from agents.channel_pilot import post_channel_update

GOOGLE_TOKEN_URL = "https://" + ".".join(["oauth2", "googleapis", "com"]) + "/token"
FB_GRAPH_BASE = "https://" + ".".join(["graph", "facebook", "com"]) + "/v21.0"
FB_RUPLOAD_BASE = "https://" + ".".join(["rupload", "facebook", "com"]) + "/video-upload/v21.0"


def get_secret(name):
    val = os.environ.get(name, "")
    val = re.sub(r"[\r\n\t\"']", "", val).strip()
    if name == "TELEGRAM_BOT_TOKEN":
        val = re.sub(r"^https?://[^/]+/bot", "", val)
        val = re.sub(r"^bot(?=\d+:)", "", val)
    return val


def safe_json(resp, label):
    try:
        return resp.json()
    except Exception:
        print(f"❌ {label} Non-JSON Response (HTTP {resp.status_code}): {scrub_secrets(resp.text[:300])}")
        return {}


def upload_youtube_short(video_path, title, description, tags=None, pinned_comment=None):
    refresh_token = get_secret("YT_REFRESH_TOKEN")
    client_id = get_secret("YT_CLIENT_ID")
    client_secret = get_secret("YT_CLIENT_SECRET")

    if not refresh_token or not client_id or not client_secret:
        print("⚠️ YouTube secrets missing—skipping YouTube upload.")
        return {"status": "SKIPPED"}

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=GOOGLE_TOKEN_URL,
        client_id=client_id,
        client_secret=client_secret
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:95],
            "description": description,
            "tags": (tags or ["XAUUSD", "Gold Trading", "Smart Money Concepts", "FR6FX", "Shorts"])[:18],
            "categoryId": "27"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    res = youtube.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    vid_id = res["id"]
    vid_url = "https://" + ".".join(["www", "youtube", "com"]) + f"/watch?v={vid_id}"
    print(f"✅ YouTube Short Live: {vid_url}")

    if pinned_comment:
        try:
            youtube.commentThreads().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": vid_id,
                        "topLevelComment": {
                            "snippet": {"textOriginal": pinned_comment}
                        }
                    }
                }
            ).execute()
            print("✅ YouTube SEO Top Comment Posted")
        except Exception as ce:
            print("⚠️ YouTube Comment Skipped:", ce)

    return {"status": "OK", "video_id": vid_id, "url": vid_url}


def create_temp_public_url(video_path, release_tag):
    gh_bin = shutil.which("gh")
    if not gh_bin:
        print("⚠️ GitHub CLI (gh) not installed; skipping temporary public URL.")
        return ""

    repo = get_secret("GITHUB_REPOSITORY")
    if not repo:
        print("⚠️ GITHUB_REPOSITORY missing; cannot build temporary release URL.")
        return ""

    try:
        subprocess.run(
            [gh_bin, "release", "delete", release_tag, "-y"],
            cwd=os.getcwd(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        create = subprocess.run(
            [gh_bin, "release", "create", release_tag, video_path, "--title", "FR6FX Media", "--notes", "Auto"],
            cwd=os.getcwd(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if create.returncode != 0:
            print(f"⚠️ Could not create temporary release: {create.stderr.strip() or create.stdout.strip()}")
            return ""
    except Exception as e:
        print(f"⚠️ Could not create temporary release: {e}")
        return ""

    # Prefer exact asset URL from GitHub API/CLI to avoid filename/encoding assumptions.
    for _ in range(12):
        try:
            view = subprocess.run(
                [gh_bin, "release", "view", release_tag, "--json", "assets,url"],
                cwd=os.getcwd(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if view.returncode == 0 and view.stdout.strip():
                data = json.loads(view.stdout)
                assets = data.get("assets") or []
                fname = os.path.basename(video_path)
                for asset in assets:
                    name = str(asset.get("name", ""))
                    url = str(asset.get("url", "") or asset.get("apiUrl", ""))
                    if name == fname and url.startswith("https://"):
                        return url
                for asset in assets:
                    url = str(asset.get("url", ""))
                    if url.startswith("https://"):
                        return url
        except Exception as e:
            print("⚠️ GitHub release asset lookup failed:", scrub_secrets(str(e)))
        time.sleep(5)

    # Fallback to conventional release download URL.
    fname = os.path.basename(video_path)
    gh_host = ".".join(["github", "com"])
    return f"https://{gh_host}/{repo}/releases/download/{release_tag}/{fname}"
def upload_instagram_reel(video_url, caption):
    ig_id = get_secret("IG_USER_ID")
    token = get_secret("META_ACCESS_TOKEN")
    if not ig_id or not token:
        print("⚠️ Instagram secrets missing—skipping Instagram upload.")
        return {"status": "SKIPPED"}

    resp = requests.post(
        f"{FB_GRAPH_BASE}/{ig_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": token
        },
        timeout=30
    )
    resp.raise_for_status()
    r = safe_json(resp, "Instagram Container")
    creation_id = r.get("id")
    if not creation_id:
        print("❌ Instagram Container Error:", scrub_secrets(r))
        return {"status": "ERROR", "detail": r}

    finished = False
    for _ in range(30):
        time.sleep(10)
        st_resp = requests.get(
            f"{FB_GRAPH_BASE}/{creation_id}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=20
        )
        st_resp.raise_for_status()
        st_data = safe_json(st_resp, "Instagram Status")
        st = st_data.get("status_code")
        if st == "FINISHED":
            finished = True
            break
        if st == "ERROR" or st_data.get("error"):
            print("❌ Instagram Processing Failed:", scrub_secrets(st_data))
            return {"status": "ERROR", "detail": st_data}
        if st != "IN_PROGRESS":
            return {"status": "ERROR", "detail": {"message": "Unexpected Instagram status response", "response": st_data}}

    if not finished:
        print("❌ Instagram processing timed out before FINISHED.")
        return {"status": "ERROR", "detail": "IG processing timeout"}

    pub_resp = requests.post(
        f"{FB_GRAPH_BASE}/{ig_id}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30
    )
    pub_resp.raise_for_status()
    pub_json = safe_json(pub_resp, "Instagram Publish")
    if pub_json.get("id"):
        print("✅ Instagram Reel Live:", scrub_secrets(pub_json))
        return {"status": "OK", "media_id": pub_json["id"]}
    print("❌ Instagram Publish Error:", scrub_secrets(pub_json))
    return {"status": "ERROR", "detail": scrub_secrets(pub_json)}


def upload_facebook_reel(video_url, caption):
    page_id = get_secret("FB_PAGE_ID")
    page_token = get_secret("FB_PAGE_TOKEN")
    if not page_id or not page_token:
        print("⚠️ Facebook secrets missing—skipping Facebook upload.")
        return {"status": "SKIPPED"}

    start_resp = requests.post(
        f"{FB_GRAPH_BASE}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": page_token},
        timeout=30
    )
    start_resp.raise_for_status()
    start_data = safe_json(start_resp, "Facebook Start")
    video_id = start_data.get("video_id")
    if not video_id:
        print("❌ Facebook Start Error")
        return {"status": "ERROR", "detail": scrub_secrets(start_data)}

    up_resp = requests.post(
        f"{FB_RUPLOAD_BASE}/{video_id}",
        headers={"Authorization": f"OAuth {page_token}", "file_url": video_url},
        timeout=30
    )
    if up_resp.status_code >= 400:
        print("❌ Facebook Upload Error:", scrub_secrets(up_resp.text[:300]))
        return {"status": "ERROR", "video_id": video_id, "detail": "FB_UPLOAD_ERROR"}

    fin_resp = requests.post(
        f"{FB_GRAPH_BASE}/{page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": caption,
            "access_token": page_token
        },
        timeout=30
    )
    fin_resp.raise_for_status()
    fin_json = safe_json(fin_resp, "Facebook Finish")
    ok = bool(fin_json.get("success"))
    if ok:
        print("✅ Facebook Reel Live:", scrub_secrets(fin_json))
    else:
        print("❌ Facebook Finish Error:", scrub_secrets(fin_json))
    return {"status": "OK" if ok else "ERROR", "video_id": video_id, "detail": fin_json}

def alert_on_platform_errors(results):
    """Pings the private/admin Telegram if YouTube, Instagram, or Facebook fails.

    Internal errors can contain URLs with tokens, so they must never fall back to
    the public channel and must be scrubbed before sending.
    """
    bot_tok = get_secret("TELEGRAM_BOT_TOKEN")
    admin_chat = get_secret("PRIVATE_TELEGRAM_ID")
    if not bot_tok or not admin_chat:
        print("⚠️ PRIVATE_TELEGRAM_ID missing; internal error alert skipped (public channel protected).")
        return

    failures = []
    for plat, info in results.items():
        if isinstance(info, dict) and info.get("status") == "ERROR":
            detail = scrub_secrets(str(info.get("detail", "Unknown error")), max_length=180)
            failures.append(f"• <b>{plat.upper()}</b>: <code>{html.escape(detail)}</code>")

    if failures:
        msg = (
            "🚨 <b>FR6FX Platform Auth / Upload Warning</b>\n\n"
            + "\n".join(failures)
            + "\n\n<i>Check Meta / YouTube API tokens in GitHub Secrets.</i>"
        )
        try:
            tg_api = "https://" + ".".join(["api", "telegram", "org"]) + f"/bot{bot_tok}/sendMessage"
            response = requests.post(
                tg_api,
                data={"chat_id": admin_chat, "text": msg, "parse_mode": "HTML"},
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
            if not payload.get("ok"):
                print("⚠️ Telegram admin alert rejected:", scrub_secrets(payload))
        except Exception as e:
            print("⚠️ Telegram admin alert failed:", scrub_secrets(str(e)))

def save_run_state(data, seo, results):
    os.makedirs("state", exist_ok=True)
    smc = data.get("smc", {})
    record = {
        "published_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "session": data.get("session"),
        "hook_title": data.get("hook_headline") or data.get("hook_title"),
        "yt_title": seo.get("yt_title"),
        "live_price": smc.get("live_price"),
        "bias_label": smc.get("bias_label"),
        "trade_setup": smc.get("trade_setup"),
        "platforms": scrub_secrets(results),
    }
    with open("state/last_run.json", "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)

    log_path = "state/analytics_log.json"
    history = []
    if os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            backup = log_path + ".corrupt"
            try:
                os.replace(log_path, backup)
                print(f"⚠️ Corrupt analytics log backed up to {backup}")
            except OSError as e:
                print(f"⚠️ Could not back up corrupt analytics log: {e}")
            history = []
    if not isinstance(history, list):
        history = []
    history.append(record)
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(scrub_secrets(history[-60:]), f, indent=2)


def broadcast_reel(
    video_path,
    yt_title,
    yt_desc,
    yt_tags,
    yt_comment,
    ig_caption,
    fb_caption,
    tag_name,
    previous_results=None,
):
    outcomes = {}
    previous_results = previous_results if isinstance(previous_results, dict) else {}
    previous_youtube = previous_results.get("youtube")
    if isinstance(previous_youtube, dict) and previous_youtube.get("status") == "OK":
        outcomes["youtube"] = previous_youtube
    else:
        try:
            outcomes["youtube"] = upload_youtube_short(video_path, yt_title, yt_desc, yt_tags, yt_comment)
        except Exception as e:
            safe_error = scrub_secrets(str(e))
            print("❌ YouTube Upload Error:", safe_error)
            outcomes["youtube"] = {"status": "ERROR", "detail": safe_error}

    pending_instagram = not (
        isinstance(previous_results.get("instagram"), dict)
        and previous_results["instagram"].get("status") == "OK"
    )
    pending_facebook = not (
        isinstance(previous_results.get("facebook"), dict)
        and previous_results["facebook"].get("status") == "OK"
    )
    need_public = (
        pending_instagram and bool(get_secret("IG_USER_ID") and get_secret("META_ACCESS_TOKEN"))
    ) or (
        pending_facebook and bool(get_secret("FB_PAGE_ID") and get_secret("FB_PAGE_TOKEN"))
    )
    public_mp4_url = ""
    if need_public:
        public_mp4_url = create_temp_public_url(video_path, tag_name)

    try:
        for platform, pending in (("instagram", pending_instagram), ("facebook", pending_facebook)):
            previous = previous_results.get(platform)
            if isinstance(previous, dict) and previous.get("status") == "OK":
                outcomes[platform] = previous
                continue
            configured = (
                bool(get_secret("IG_USER_ID") and get_secret("META_ACCESS_TOKEN"))
                if platform == "instagram"
                else bool(get_secret("FB_PAGE_ID") and get_secret("FB_PAGE_TOKEN"))
            )
            if not pending or not configured:
                outcomes[platform] = {"status": "SKIPPED"}
                continue
            if not public_mp4_url:
                outcomes[platform] = {"status": "ERROR", "detail": "No public MP4 URL (gh release failed)"}
                continue
            try:
                if platform == "instagram":
                    outcomes[platform] = upload_instagram_reel(public_mp4_url, ig_caption)
                else:
                    outcomes[platform] = upload_facebook_reel(public_mp4_url, fb_caption)
            except Exception as e:
                print(f"❌ {platform.title()} Upload Error:", scrub_secrets(str(e)))
                outcomes[platform] = {"status": "ERROR", "detail": scrub_secrets(str(e))}
    finally:
        if public_mp4_url:
            gh_bin = shutil.which("gh")
            if gh_bin:
                subprocess.run([gh_bin, "release", "delete", tag_name, "-y"], stderr=subprocess.DEVNULL)

    return outcomes


def _finalize_weekend_queue(data, results):
    """Persist channel outcomes and mark the slot used only when no channel failed."""
    slot = data.get("weekend_slot")
    queue_path = "queue/weekend_reels.json"
    if not slot:
        return
    if not os.path.exists(queue_path):
        raise FileNotFoundError(f"Weekend slot {slot!r} exists in analysis output, but {queue_path} is missing")
    with open(queue_path, "r", encoding="utf-8") as f:
        queue = json.load(f)
    if not isinstance(queue, list):
        raise ValueError(f"{queue_path} must contain a JSON list")
    matched = False
    for item in queue:
        if not isinstance(item, dict) or item.get("slot") != slot:
            continue
        matched = True
        item["publish_results"] = scrub_secrets(results)
        failed = any(
            isinstance(info, dict) and info.get("status") == "ERROR"
            for info in results.values()
        )
        published = any(
            isinstance(info, dict) and info.get("status") == "OK"
            for info in results.values()
        )
        item["used"] = published and not failed
        item["status"] = "published" if item["used"] else ("partial_failure" if failed else "pending_delivery")
    if not matched:
        raise ValueError(f"Weekend queue slot {slot!r} was not found")
    temp_path = queue_path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2)
    os.replace(temp_path, queue_path)


def main():
    with open("assets/analysis_output.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise SystemExit("assets/analysis_output.json must contain a JSON object")

    smc = data.get("smc", {})
    session_name = data.get("session", "LONDON SESSION")

    # 1. Load ReachBoost SEO package if present, otherwise fall back to seo_engine
    if os.path.exists("data/seo_package.json"):
        with open("data/seo_package.json", "r", encoding="utf-8") as f:
            rb_seo = json.load(f)
        if not isinstance(rb_seo, dict):
            rb_seo = {}
        seo = {
            "yt_title": rb_seo.get("yt_title") or f"XAUUSD {session_name} Setup #Shorts",
            "yt_description": rb_seo.get("yt_description", ""),
            "yt_tags": rb_seo.get("yt_tags", []),
            "yt_pinned_comment": rb_seo.get("yt_pinned_comment", ""),
            "ig_caption": rb_seo.get("ig_fb_caption", ""),
            "fb_caption": rb_seo.get("ig_fb_caption", ""),
        }
        print("📦 Loaded ReachBoost SEO package from data/seo_package.json")
    else:
        seo = data.get("seo") or build_seo_package(smc, session_name, data)
    if not isinstance(seo, dict):
        seo = build_seo_package(smc, session_name, data)

    results = {}
    yt_url = ""

    # 2. Publish Reel to YouTube, Instagram, and Facebook first so we get the live YouTube URL
    video_path = "assets/final_reel.mp4"
    if os.path.exists(video_path):
        reel_res = broadcast_reel(
            video_path,
            seo.get("yt_title") or f"XAUUSD {session_name} Setup #Shorts",
            seo.get("yt_description", ""),
            seo.get("yt_tags"),
            seo.get("yt_pinned_comment"),
            seo.get("ig_caption", ""),
            seo.get("fb_caption", ""),
            "fr6fx-temp-main",
            previous_results=data.get("previous_platform_results"),
        )
        results.update(reel_res)
        yt_url = reel_res.get("youtube", {}).get("url", "")
    else:
        detail = f"Missing required video artifact: {video_path}"
        print(f"❌ {detail}")
        # Mark as ERROR so weekend queue slots are not finalized as published.
        results["render"] = {"status": "ERROR", "detail": detail}
        results["youtube"] = {"status": "ERROR", "detail": detail}
        results["instagram"] = {"status": "SKIPPED", "detail": detail}
        results["facebook"] = {"status": "SKIPPED", "detail": detail}

    # 3. Hand off to Agent 6 (ChannelPilot) to publish chart, reel & weekend poll to Telegram
    previous_platform_results = data.get("previous_platform_results")
    if not isinstance(previous_platform_results, dict):
        previous_platform_results = {}
    previous_telegram = previous_platform_results.get("telegram")
    if isinstance(previous_telegram, dict) and previous_telegram.get("status") == "OK":
        results["telegram"] = previous_telegram
    else:
        try:
            tg_result = post_channel_update(
                "assets/final_reel.mp4",
                "assets/telegram_chart.png",
                data,
                yt_url=yt_url,
                previous_results=previous_telegram,
            )
            if tg_result is None:
                results["telegram"] = {"status": "SKIPPED"}
            elif isinstance(tg_result, dict):
                results["telegram"] = tg_result
            else:
                results["telegram"] = {
                    "status": "OK" if tg_result else "ERROR",
                    "detail": "" if tg_result else "One or more Telegram sends failed",
                }
        except Exception as e:
            safe_error = scrub_secrets(str(e))
            print("❌ ChannelPilot Error:", safe_error)
            results["telegram"] = {"status": "ERROR", "detail": safe_error}

    save_run_state(data, seo, results)
    alert_on_platform_errors(results)

    failed = [
        plat
        for plat, info in results.items()
        if isinstance(info, dict) and info.get("status") == "ERROR"
    ]
    if failed:
        print(f"❌ Platform failures: {', '.join(failed)}")
    _finalize_weekend_queue(data, results)
    print("📊 Run state saved to state/last_run.json")

    if failed:
        raise SystemExit(f"Platform failures: {', '.join(failed)}")



if __name__ == "__main__":
    main()
