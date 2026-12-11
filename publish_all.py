import html
import json
import os
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime

import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from config import load_env, scrub_secrets

load_env()

from agents.channel_pilot import post_channel_update
from seo_engine import build_seo_package, sanitize_yt_metadata

GOOGLE_TOKEN_URL = "https://" + ".".join(["oauth2", "googleapis", "com"]) + "/token"
GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v21.0").strip() or "v21.0"
FB_GRAPH_BASE = "https://" + ".".join(["graph", "facebook", "com"]) + f"/{GRAPH_VERSION}"
FB_RUPLOAD_BASE = (
    "https://" + ".".join(["rupload", "facebook", "com"]) + f"/video-upload/{GRAPH_VERSION}"
)


def get_secret(name):
    val = os.environ.get(name, "")
    val = re.sub(r"[\r\n\t\"']", "", val).strip()
    if name == "TELEGRAM_BOT_TOKEN":
        m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{25,60}", val)
        if m:
            val = m.group(0)
    return val


def safe_json(resp, label):
    try:
        return resp.json()
    except Exception:
        print(
            f"❌ {label} Non-JSON Response (HTTP {resp.status_code}): {scrub_secrets(resp.text[:300])}"
        )
        return {}


def check_meta(resp, label):
    """Like raise_for_status(), but keeps Meta's JSON error body in the exception."""
    if resp.status_code >= 400:
        raise RuntimeError(f"{label} HTTP {resp.status_code}: {scrub_secrets(resp.text[:400])}")


def upload_youtube_short(
    video_path, title, description, tags=None, pinned_comment=None
):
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
        client_secret=client_secret,
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:95],
            "description": description,
            "tags": (
                tags
                or ["XAUUSD", "Gold Trading", "Smart Money Concepts", "FR6FX", "Shorts"]
            )[:18],
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(
        video_path, chunksize=-1, resumable=True, mimetype="video/mp4"
    )
    res = (
        youtube.videos()
        .insert(part="snippet,status", body=body, media_body=media)
        .execute()
    )
    vid_id = res["id"]
    vid_url = f"https://youtube.com/shorts/{vid_id}"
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
                        },
                    }
                },
            ).execute()
            print("✅ YouTube link comment posted (the API cannot pin it; pin it manually in YouTube Studio)")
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
            [gh_bin, "release", "delete", release_tag, "-y", "--cleanup-tag"],
            cwd=os.getcwd(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        create = subprocess.run(
            [
                gh_bin,
                "release",
                "create",
                release_tag,
                video_path,
                "--title",
                "FR6FX Media",
                "--notes",
                "Auto",
            ],
            cwd=os.getcwd(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if create.returncode != 0:
            print(
                f"⚠️ Could not create temporary release: {create.stderr.strip() or create.stdout.strip()}"
            )
            return ""
    except Exception as e:
        print(f"⚠️ Could not create temporary release: {e}")
        return ""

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

    fname = os.path.basename(video_path)
    return f"https://github.com/{repo}/releases/download/{release_tag}/{fname}"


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
            "access_token": token,
        },
        timeout=30,
    )
    check_meta(resp, "Instagram Container")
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
            timeout=20,
        )
        check_meta(st_resp, "Instagram Status")
        st_data = safe_json(st_resp, "Instagram Status")
        st = st_data.get("status_code")
        if st == "FINISHED":
            finished = True
            break
        if st == "ERROR" or st_data.get("error"):
            print("❌ Instagram Processing Failed:", scrub_secrets(st_data))
            return {"status": "ERROR", "detail": st_data}
        if st != "IN_PROGRESS":
            return {
                "status": "ERROR",
                "detail": {
                    "message": "Unexpected Instagram status response",
                    "response": st_data,
                },
            }

    if not finished:
        print("❌ Instagram processing timed out before FINISHED.")
        return {"status": "ERROR", "detail": "IG processing timeout"}

    pub_resp = requests.post(
        f"{FB_GRAPH_BASE}/{ig_id}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    check_meta(pub_resp, "Instagram Publish")
    pub_json = safe_json(pub_resp, "Instagram Publish")
    if pub_json.get("id"):
        print("✅ Instagram Reel Live:", scrub_secrets(pub_json))
        return {"status": "OK", "media_id": pub_json["id"]}
    print("❌ Instagram Publish Error:", scrub_secrets(pub_json))
    return {"status": "ERROR", "detail": scrub_secrets(pub_json)}


def upload_facebook_reel(video_url, caption, first_comment=""):
    page_id = get_secret("FB_PAGE_ID")
    page_token = get_secret("FB_PAGE_TOKEN")
    if not page_id or not page_token:
        print("⚠️ Facebook secrets missing—skipping Facebook upload.")
        return {"status": "SKIPPED"}

    start_resp = requests.post(
        f"{FB_GRAPH_BASE}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": page_token},
        timeout=30,
    )
    check_meta(start_resp, "Facebook Start")
    start_data = safe_json(start_resp, "Facebook Start")
    video_id = start_data.get("video_id")
    if not video_id:
        print("❌ Facebook Start Error")
        return {"status": "ERROR", "detail": scrub_secrets(start_data)}

    up_resp = requests.post(
        f"{FB_RUPLOAD_BASE}/{video_id}",
        headers={"Authorization": f"OAuth {page_token}", "file_url": video_url},
        timeout=30,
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
            "access_token": page_token,
        },
        timeout=30,
    )
    check_meta(fin_resp, "Facebook Finish")
    fin_json = safe_json(fin_resp, "Facebook Finish")
    ok = bool(fin_json.get("success"))
    if ok:
        print("✅ Facebook Reel Live:", scrub_secrets(fin_json))
        if video_id and first_comment:
            try:
                requests.post(
                    f"{FB_GRAPH_BASE}/{video_id}/comments",
                    data={"message": first_comment, "access_token": page_token},
                    timeout=15,
                )
                print("✅ Facebook SEO First Comment Posted")
            except Exception as ce:
                print("⚠️ Facebook First Comment Skipped:", ce)
    else:
        print("❌ Facebook Finish Error:", scrub_secrets(fin_json))
    return {"status": "OK" if ok else "ERROR", "video_id": video_id, "detail": fin_json}


def wait_for_facebook_processing(video_id, page_token, timeout_sec=240):
    """Poll the reel until Meta has fetched the file (so deleting the release is safe)."""
    deadline = time.time() + timeout_sec
    last = "unknown"
    while time.time() < deadline:
        try:
            r = requests.get(
                f"{FB_GRAPH_BASE}/{video_id}",
                params={"fields": "status", "access_token": page_token},
                timeout=20,
            )
            st = safe_json(r, "Facebook Status").get("status") or {}
            last = str(st.get("video_status", "unknown"))
            if last in ("ready", "published", "complete"):
                return True
            if last == "error":
                print("❌ Facebook processing error:", scrub_secrets(st))
                return False
        except Exception as e:
            print("⚠️ Facebook status poll failed:", scrub_secrets(str(e)))
        time.sleep(10)
    print(f"⚠️ Facebook still '{last}' after {timeout_sec}s; continuing.")
    return False


def send_private_summary_notification(
    yt_res, ig_res, fb_res, tg_res, session_name, is_weekend=False
):
    bot_token = get_secret("TELEGRAM_BOT_TOKEN")
    chat_id = get_secret("PRIVATE_TELEGRAM_ID")
    if not bot_token or not chat_id:
        return

    def _why(res):
        detail = res.get("detail") if isinstance(res, dict) else ""
        return f" - {html.escape(str(scrub_secrets(str(detail)))[:180])}" if detail else ""

    mode_tag = "WEEKEND MASTERCLASS" if is_weekend else "LIVE DESK"
    yt_line = (
        f"✅ YouTube Shorts: {html.escape(yt_res['url'])}"
        if yt_res.get("status") == "OK"
        else f"⚠️ YouTube: {html.escape(str(yt_res.get('status')))}{_why(yt_res)}"
    )
    ig_line = (
        "✅ Instagram Reels: Published"
        if ig_res.get("status") == "OK"
        else f"⚠️ Instagram: {html.escape(str(ig_res.get('status')))}{_why(ig_res)}"
    )
    fb_line = (
        "✅ Facebook Reels: Published"
        if fb_res.get("status") == "OK"
        else f"⚠️ Facebook: {html.escape(str(fb_res.get('status')))}{_why(fb_res)}"
    )
    tg_status = tg_res.get("status") if isinstance(tg_res, dict) else "SKIPPED"
    tg_line = (
        "✅ Public Telegram Channel: Chart + Video Sent"
        if tg_status == "OK"
        else f"⚠️ Telegram Channel: {html.escape(str(tg_status))}"
    )

    msg = (
        f"🚀 <b>FR6FX {html.escape(mode_tag)} ({html.escape(session_name)})</b>\n\n"
        f"{yt_line}\n{ig_line}\n{fb_line}\n{tg_line}"
    )
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            data={
                "chat_id": chat_id,
                "text": msg,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        resp.raise_for_status()
        payload = safe_json(resp, "Private Telegram Summary")
        if not payload.get("ok"):
            print("⚠️ Private Telegram summary returned error:", scrub_secrets(payload))
    except Exception as e:
        print("⚠️ Private Telegram summary failed:", scrub_secrets(str(e)))


def load_json_safe(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def append_analytics_log(entry):
    os.makedirs("state", exist_ok=True)
    log_path = "state/analytics_log.json"
    logs = load_json_safe(log_path, [])
    if not isinstance(logs, list):
        logs = []
    entry = scrub_secrets(entry)
    if logs and isinstance(logs[-1], dict) and logs[-1].get("run_key") == entry.get("run_key"):
        logs[-1] = entry  # a retry of the same snapshot updates its row instead of adding a duplicate
    else:
        logs.append(entry)
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(logs[-120:], f, indent=2)


def main():
    video_path = "assets/xauusd_reel.mp4"
    chart_path = "assets/xauusd_chart.png"
    analysis_path = "assets/analysis.json"

    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Missing rendered video at {video_path}")

    with open(analysis_path, "r", encoding="utf-8") as f:
        analysis = json.load(f)

    smc = analysis["smc"]
    session = analysis["session"]
    is_weekend = False

    pre_seo = analysis.get("seo") or {}
    if pre_seo.get("yt_title"):
        seo = dict(pre_seo)
        seo.setdefault("ig_caption", pre_seo.get("ig_fb_caption", ""))
        seo.setdefault("fb_caption", pre_seo.get("ig_fb_caption", ""))
        seo.setdefault("yt_description", "")
        seo.setdefault("yt_pinned_comment", "")
        seo.setdefault("yt_tags", [])
    else:  # analysis carried no SEO package: build one (single LLM call)
        seo = build_seo_package(smc, session, analysis)
    seo = sanitize_yt_metadata(seo)

    fb_first_comment = pre_seo.get("fb_first_comment", "")

    # One key per MT5 snapshot + session. (LLM text such as the hook changes on every run,
    # so it must NOT be part of the key or retries would republish.)
    snapshot = smc.get("exported_utc") or ""
    if not snapshot:
        raise RuntimeError("smc data has no exported_utc; cannot build a safe run key")
    run_key = "|".join(str(part) for part in (session, is_weekend, snapshot))
    previous_run = load_json_safe("state/last_run.json", {})
    previous_platforms = (
        previous_run.get("platforms", {})
        if isinstance(previous_run, dict) and previous_run.get("run_key") == run_key
        else {}
    )

    yt_res = {"status": "SKIPPED"}
    ig_res = {"status": "SKIPPED"}
    fb_res = {"status": "SKIPPED"}
    tg_res = {"status": "SKIPPED"}

    def save_progress():
        """Write state/last_run.json NOW. If anything later crashes, a rerun of the same snapshot
        knows what is already live and will not post it twice."""
        os.makedirs("state", exist_ok=True)
        record = scrub_secrets(
            {
                "run_key": run_key,
                "published_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                "session": session,
                "is_weekend": is_weekend,
                "hook_title": analysis.get("hook_title", ""),
                "yt_title": seo["yt_title"],
                "platforms": {
                    "youtube": yt_res,
                    "instagram": ig_res,
                    "facebook": fb_res,
                    "telegram_channel": tg_res,
                },
            }
        )
        with open("state/last_run.json", "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2)
        return record

    prev_yt = previous_platforms.get("youtube")
    if isinstance(prev_yt, dict) and prev_yt.get("status") == "OK":
        yt_res = prev_yt
        print(f"ℹ️ Reusing already-published YouTube Short: {yt_res.get('url', '')}")
    else:
        try:
            yt_res = upload_youtube_short(
                video_path,
                seo["yt_title"],
                seo["yt_description"],
                tags=seo["yt_tags"],
                pinned_comment=seo["yt_pinned_comment"],
            )
        except Exception as e:
            yt_res = {"status": "ERROR", "detail": scrub_secrets(str(e))}
            print("❌ YouTube Upload Error:", yt_res["detail"])

    save_progress()

    prev_ig = previous_platforms.get("instagram")
    if isinstance(prev_ig, dict) and prev_ig.get("status") == "OK":
        ig_res = prev_ig
        print("ℹ️ Reusing already-published Instagram Reel.")

    prev_fb = previous_platforms.get("facebook")
    if isinstance(prev_fb, dict) and prev_fb.get("status") == "OK":
        fb_res = prev_fb
        print("ℹ️ Reusing already-published Facebook Reel.")

    need_ig = ig_res.get("status") != "OK" and bool(
        get_secret("IG_USER_ID") and get_secret("META_ACCESS_TOKEN")
    )
    need_fb = fb_res.get("status") != "OK" and bool(
        get_secret("FB_PAGE_ID") and get_secret("FB_PAGE_TOKEN")
    )

    if need_ig or need_fb:
        release_tag = f"fr6fx-temp-{os.environ.get('GITHUB_RUN_ID', 'local')}"
        public_url = create_temp_public_url(video_path, release_tag)
        try:
            if public_url:
                if need_ig:
                    try:
                        ig_res = upload_instagram_reel(public_url, seo["ig_caption"])
                    except Exception as e:
                        ig_res = {"status": "ERROR", "detail": scrub_secrets(str(e))}
                        print("❌ Instagram Upload Error:", ig_res["detail"])

                if need_fb:
                    try:
                        fb_res = upload_facebook_reel(
                            public_url, seo["fb_caption"], fb_first_comment
                        )
                    except Exception as e:
                        fb_res = {"status": "ERROR", "detail": scrub_secrets(str(e))}
                        print("❌ Facebook Upload Error:", fb_res["detail"])

                # Meta pulls the release MP4 asynchronously: wait until it is done before deleting it.
                if fb_res.get("status") == "OK" and fb_res.get("video_id"):
                    wait_for_facebook_processing(fb_res["video_id"], get_secret("FB_PAGE_TOKEN"))
            else:
                if need_ig:
                    ig_res = {
                        "status": "ERROR",
                        "detail": "Missing temporary public URL",
                    }
                if need_fb:
                    fb_res = {
                        "status": "ERROR",
                        "detail": "Missing temporary public URL",
                    }
        finally:
            gh_bin = shutil.which("gh")
            if gh_bin:
                subprocess.run(
                    [gh_bin, "release", "delete", release_tag, "-y", "--cleanup-tag"],
                    cwd=os.getcwd(),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

    save_progress()

    prev_tg = previous_platforms.get("telegram_channel")
    if isinstance(prev_tg, dict) and prev_tg.get("status") == "OK":
        tg_res = prev_tg
        print("ℹ️ Reusing already-published Telegram channel update.")
    else:
        try:
            tg_out = post_channel_update(
                video_path,
                chart_path,
                analysis,
                yt_url=yt_res.get("url", ""),
                previous_results=prev_tg if isinstance(prev_tg, dict) else None,
            )
            if tg_out:
                tg_res = tg_out
        except Exception as e:  # never lose the YouTube/IG/FB record because Telegram threw
            tg_res = {"status": "ERROR", "detail": scrub_secrets(str(e))}
            print("❌ Telegram channel update error:", tg_res["detail"])
    save_progress()

    send_private_summary_notification(
        yt_res, ig_res, fb_res, tg_res, session, is_weekend=is_weekend
    )

    statuses = [r.get("status") for r in (yt_res, ig_res, fb_res, tg_res)]
    any_failed = any(s == "ERROR" for s in statuses)

    run_record = save_progress()
    append_analytics_log(run_record)

    if any_failed:
        failed_names = [
            name
            for name, res in (
                ("youtube", yt_res),
                ("instagram", ig_res),
                ("facebook", fb_res),
                ("telegram_channel", tg_res),
            )
            if res.get("status") == "ERROR"
        ]
        raise RuntimeError(f"Publishing failed for: {', '.join(failed_names)}")


if __name__ == "__main__":
    main()
