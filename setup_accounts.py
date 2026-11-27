"""
AI Content Crew — Account Setup & Connection Tester
Run this to connect and verify your YouTube + Facebook accounts.

Usage:
    python setup_accounts.py
"""

import sys
import json
import shutil
from pathlib import Path

# Ensure project is importable
sys.path.insert(0, str(Path(__file__).parent))

from core.config import settings

DIVIDER = "━" * 60
ENV_FILE = settings.project_root / ".env"
ENV_EXAMPLE = settings.project_root / ".env.example"


def main():
    print()
    print("🎬 AI Content Crew — Account Setup")
    print(DIVIDER)
    print()

    # Ensure .env exists
    if not ENV_FILE.exists():
        if ENV_EXAMPLE.exists():
            shutil.copy(ENV_EXAMPLE, ENV_FILE)
            print("📄 Created .env from .env.example")
        else:
            ENV_FILE.touch()
            print("📄 Created empty .env file")
        print()

    while True:
        print("What do you want to set up?")
        print("  1. YouTube Channel (YouTube Data API v3)")
        print("  2. Facebook Page (Graph API)")
        print("  3. Test YouTube Connection")
        print("  4. Test Facebook Connection")
        print("  5. Test ALL Connections")
        print("  6. Show Current Config Status")
        print("  0. Exit")
        print()
        choice = input("Choose [0-6]: ").strip()

        if choice == "1":
            setup_youtube()
        elif choice == "2":
            setup_facebook()
        elif choice == "3":
            test_youtube()
        elif choice == "4":
            test_facebook()
        elif choice == "5":
            test_youtube()
            test_facebook()
        elif choice == "6":
            show_config_status()
        elif choice == "0":
            print("Done!")
            break
        else:
            print("Invalid choice.\n")


# ── YouTube Setup ───────────────────────────────────────────────

def setup_youtube():
    print()
    print("📺 YouTube Setup — Step by Step")
    print(DIVIDER)
    print()
    print("You need a Google Cloud project with YouTube Data API v3 enabled.")
    print("This is 100% FREE — the YouTube API has generous free quotas.")
    print()
    print("STEP 1: Create a Google Cloud Project")
    print("  → Go to: https://console.cloud.google.com/")
    print("  → Click 'Select a project' → 'New Project'")
    print("  → Name it: 'AI Content Crew' (or anything)")
    print("  → Click 'Create'")
    print()
    input("Press Enter when done...")

    print()
    print("STEP 2: Enable YouTube Data API v3")
    print("  → Go to: https://console.cloud.google.com/apis/library")
    print("  → Search for 'YouTube Data API v3'")
    print("  → Click it → Click 'Enable'")
    print()
    print("  ALSO enable 'YouTube Analytics API':")
    print("  → Search for 'YouTube Analytics API'")
    print("  → Click it → Click 'Enable'")
    print()
    input("Press Enter when done...")

    print()
    print("STEP 3: Create OAuth 2.0 Credentials")
    print("  → Go to: https://console.cloud.google.com/apis/credentials")
    print("  → Click '+ Create Credentials' → 'OAuth client ID'")
    print()
    print("  If asked to configure consent screen first:")
    print("    → User Type: 'External' → Create")
    print("    → App name: 'AI Content Crew'")
    print("    → User support email: your email")
    print("    → Developer contact: your email")
    print("    → Save and Continue through all steps")
    print("    → Under 'Test users', add your own Gmail")
    print("    → Back to Credentials page")
    print()
    print("  For the OAuth client ID:")
    print("    → Application type: 'Desktop app'")
    print("    → Name: 'AI Content Crew'")
    print("    → Click 'Create'")
    print()
    print("  You'll get a Client ID and Client Secret.")
    print()

    client_id = input("Paste your Client ID: ").strip()
    client_secret = input("Paste your Client Secret: ").strip()

    if client_id and client_secret:
        _update_env("YOUTUBE_CLIENT_ID", client_id)
        _update_env("YOUTUBE_CLIENT_SECRET", client_secret)
        print()
        print("✅ YouTube credentials saved to .env")
        print()
        print("STEP 4: First-time authorization")
        print("  When you first run the pipeline or test the connection,")
        print("  a browser window will open asking you to sign in with Google")
        print("  and grant access to your YouTube channel.")
        print("  This only happens once — the token is saved for future use.")
        print()
        do_test = input("Test the connection now? (y/n): ").strip().lower()
        if do_test == "y":
            test_youtube()
    else:
        print("⚠️  Skipped — no credentials entered.")
    print()


def setup_facebook():
    print()
    print("📘 Facebook Page Setup — Step by Step")
    print(DIVIDER)
    print()
    print("You need a Meta for Developers account and a Facebook Page.")
    print("This is 100% FREE.")
    print()
    print("STEP 1: Create a Meta Developer Account")
    print("  → Go to: https://developers.facebook.com/")
    print("  → Log in with your Facebook account")
    print("  → Accept the developer terms if prompted")
    print()
    input("Press Enter when done...")

    print()
    print("STEP 2: Create a Meta App")
    print("  → Go to: https://developers.facebook.com/apps/")
    print("  → Click 'Create App'")
    print("  → App type: 'Business'")
    print("  → App name: 'AI Content Crew'")
    print("  → Click 'Create App'")
    print()
    input("Press Enter when done...")

    print()
    print("STEP 3: Get Your Page Access Token")
    print("  → Go to: https://developers.facebook.com/tools/explorer/")
    print("  → Select your app from the dropdown")
    print("  → Click 'Get Token' → 'Get Page Access Token'")
    print("  → Select your Facebook Page")
    print("  → Grant the permissions (pages_manage_posts, pages_read_engagement,")
    print("    pages_show_list, publish_video)")
    print("  → Copy the access token shown")
    print()
    print("  ⚠️  This token EXPIRES in ~1 hour. For a permanent token:")
    print("  → Go to: https://developers.facebook.com/tools/debug/accesstoken/")
    print("  → Paste your token → Click 'Debug'")
    print("  → Click 'Extend Access Token' at the bottom")
    print("  → Copy the new long-lived token (lasts ~60 days)")
    print()

    access_token = input("Paste your Page Access Token: ").strip()

    print()
    print("STEP 4: Get Your Page ID")
    print("  → Go to your Facebook Page")
    print("  → Click 'About' → scroll to 'Page transparency'")
    print("  → Your Page ID is the number shown")
    print("  → OR: use Graph API Explorer: GET /me/accounts → find your page ID")
    print()

    page_id = input("Paste your Page ID: ").strip()

    if access_token and page_id:
        _update_env("FACEBOOK_ACCESS_TOKEN", access_token)
        _update_env("FACEBOOK_PAGE_ID", page_id)
        print()
        print("✅ Facebook credentials saved to .env")
        print()
        do_test = input("Test the connection now? (y/n): ").strip().lower()
        if do_test == "y":
            test_facebook()
    else:
        print("⚠️  Skipped — missing credentials.")
    print()


# ── Connection Tests ────────────────────────────────────────────

def test_youtube():
    print()
    print("🧪 Testing YouTube Connection...")
    print(DIVIDER)

    # Reload settings from .env
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE, override=True)

    import os
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "")
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "")

    if not client_id or not client_secret:
        print("❌ YouTube credentials not found in .env")
        print("   Run option 1 to set up YouTube first.")
        print()
        return False

    print(f"  Client ID: {client_id[:20]}...")
    print(f"  Client Secret: {'*' * min(len(client_secret), 10)}")

    try:
        from bots.publisher.youtube import get_youtube_service, get_channel_stats

        print("  Authenticating... (browser may open for first-time auth)")
        service = get_youtube_service()
        print("  ✅ Authentication successful!")

        stats = get_channel_stats()
        if stats:
            print(f"  📺 Channel: {stats.get('channel_name', 'Unknown')}")
            print(f"  👥 Subscribers: {stats.get('subscribers', 0):,}")
            print(f"  👁️  Total views: {stats.get('total_views', 0):,}")
            print(f"  🎬 Videos: {stats.get('total_videos', 0)}")
        else:
            print("  ⚠️  Connected but couldn't fetch channel stats")

        print()
        print("  ✅ YouTube is ready! Bot 4 (Dash) can upload Shorts.")
        print()
        return True

    except Exception as e:
        print(f"  ❌ YouTube connection failed: {e}")
        print()
        print("  Troubleshooting:")
        print("  - Make sure YouTube Data API v3 is enabled in Google Cloud Console")
        print("  - Make sure your Gmail is added as a test user in OAuth consent screen")
        print("  - Check that Client ID and Secret are correct in .env")
        print()
        return False


def test_facebook():
    print()
    print("🧪 Testing Facebook Connection...")
    print(DIVIDER)

    from dotenv import load_dotenv
    load_dotenv(ENV_FILE, override=True)

    import os
    access_token = os.getenv("FACEBOOK_ACCESS_TOKEN", "")
    page_id = os.getenv("FACEBOOK_PAGE_ID", "")

    if not access_token or not page_id:
        print("❌ Facebook credentials not found in .env")
        print("   Run option 2 to set up Facebook first.")
        print()
        return False

    print(f"  Page ID: {page_id}")
    print(f"  Token: {access_token[:20]}...")

    try:
        import requests

        # Test: Get page info
        url = f"https://graph.facebook.com/v18.0/{page_id}"
        params = {
            "fields": "name,fan_count,followers_count,category",
            "access_token": access_token,
        }
        r = requests.get(url, params=params, timeout=15)

        if r.status_code == 200:
            data = r.json()
            print(f"  📘 Page: {data.get('name', 'Unknown')}")
            print(f"  👥 Followers: {data.get('followers_count', 0):,}")
            print(f"  ❤️  Fans: {data.get('fan_count', 0):,}")
            print(f"  📂 Category: {data.get('category', 'N/A')}")
            print()
            print("  ✅ Facebook is ready! Bot 4 (Dash) can post Reels.")

            # Check token expiry
            debug_url = f"https://graph.facebook.com/v18.0/debug_token"
            debug_params = {
                "input_token": access_token,
                "access_token": access_token,
            }
            dr = requests.get(debug_url, params=debug_params, timeout=10)
            if dr.status_code == 200:
                ddata = dr.json().get("data", {})
                expires = ddata.get("expires_at", 0)
                if expires == 0:
                    print("  🔑 Token: Never expires ✓")
                else:
                    from datetime import datetime
                    exp_date = datetime.fromtimestamp(expires)
                    days_left = (exp_date - datetime.now()).days
                    if days_left < 7:
                        print(f"  ⚠️  Token expires in {days_left} days! Renew it soon.")
                    else:
                        print(f"  🔑 Token expires: {exp_date.strftime('%Y-%m-%d')} ({days_left} days)")

            print()
            return True
        else:
            error = r.json().get("error", {})
            print(f"  ❌ Facebook API error: {error.get('message', r.text[:200])}")
            print()
            print("  Troubleshooting:")
            print("  - Token may have expired — get a new one from Graph API Explorer")
            print("  - Make sure the Page ID is correct")
            print("  - Ensure you granted publish_video permission")
            print()
            return False

    except Exception as e:
        print(f"  ❌ Facebook connection failed: {e}")
        print()
        return False


# ── Config Status ───────────────────────────────────────────────

def show_config_status():
    print()
    print("⚙️  Current Configuration Status")
    print(DIVIDER)

    from dotenv import load_dotenv
    load_dotenv(ENV_FILE, override=True)

    import os

    checks = [
        ("YouTube Client ID", "YOUTUBE_CLIENT_ID"),
        ("YouTube Client Secret", "YOUTUBE_CLIENT_SECRET"),
        ("Facebook Page ID", "FACEBOOK_PAGE_ID"),
        ("Facebook Access Token", "FACEBOOK_ACCESS_TOKEN"),
        ("Gemini API Key (optional)", "GEMINI_API_KEY"),
    ]

    for label, key in checks:
        val = os.getenv(key, "")
        if val:
            masked = val[:8] + "..." if len(val) > 8 else val
            print(f"  ✅ {label}: {masked}")
        else:
            print(f"  ❌ {label}: not set")

    # Check external tools
    print()
    print("External Tools:")
    import shutil as sh
    ffmpeg = sh.which("ffmpeg")
    ollama = sh.which("ollama")
    print(f"  {'✅' if ffmpeg else '❌'} FFmpeg: {ffmpeg or 'not found — install from ffmpeg.org'}")
    print(f"  {'✅' if ollama else '❌'} Ollama: {ollama or 'not found — install from ollama.ai'}")

    # Check database
    db_exists = settings.pipeline.db_path.exists()
    print(f"  {'✅' if db_exists else '❌'} Database: {settings.pipeline.db_path}")

    # Check brand profile
    bp = settings.pipeline.data_dir / "brand_profile.json"
    print(f"  {'✅' if bp.exists() else '❌'} Brand Profile: {bp}")

    # Check OAuth token
    yt_token = Path(settings.project_root) / settings.youtube.token_file
    print(f"  {'✅' if yt_token.exists() else '⬜'} YouTube Token: {'saved' if yt_token.exists() else 'not yet (will be created on first auth)'}")

    print()


# ── Helpers ─────────────────────────────────────────────────────

def _update_env(key: str, value: str):
    """Update a key in the .env file."""
    lines = []
    found = False

    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    new_lines = []
    for line in lines:
        if line.strip().startswith(f"{key}=") or line.strip().startswith(f"{key} ="):
            new_lines.append(f"{key}={value}")
            found = True
        else:
            new_lines.append(line)

    if not found:
        new_lines.append(f"{key}={value}")

    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
