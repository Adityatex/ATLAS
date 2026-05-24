import os
import sys
import urllib.parse
import webbrowser
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

# Configuration
PORT = 8888
REDIRECT_URI = f"http://127.0.0.1:{PORT}/callback"
SCOPES = "user-modify-playback-state user-read-playback-state user-read-currently-playing user-library-modify user-library-read playlist-read-private"

# State
client_id = ""
client_secret = ""
refresh_token = ""
got_tokens = False

class CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Suppress request logging in the console
        return

    def do_GET(self):
        global got_tokens
        parsed_url = urllib.parse.urlparse(self.path)
        if parsed_url.path == "/callback":
            query = urllib.parse.parse_qs(parsed_url.query)
            code = query.get("code")
            if code:
                code = code[0]
                tokens = exchange_code(code)
                if tokens and "refresh_token" in tokens:
                    self.send_response(200)
                    self.send_header("Content-type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"""
                    <html>
                    <head>
                        <title>Spotify Auth Success</title>
                        <style>
                            body {
                                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                                text-align: center;
                                padding-top: 100px;
                                background-color: #121212;
                                color: #E0E0E0;
                            }
                            .card {
                                background-color: #181818;
                                padding: 40px;
                                border-radius: 12px;
                                display: inline-block;
                                box-shadow: 0 8px 16px rgba(0,0,0,0.5);
                                border: 1px solid #282828;
                            }
                            h1 { color: #1DB954; margin-bottom: 20px; }
                            p { font-size: 16px; color: #B3B3B3; }
                        </style>
                    </head>
                    <body>
                        <div class="card">
                            <h1>Authorization Successful!</h1>
                            <p>ATLAS is now connected to your Spotify account.</p>
                            <p>You can close this tab and return to the terminal.</p>
                        </div>
                    </body>
                    </html>
                    """)
                    got_tokens = True
                else:
                    self.send_response(400)
                    self.send_header("Content-type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"Failed to exchange auth code for refresh token.")
            else:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"No code parameter found in callback URL.")
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")

def exchange_code(code):
    global client_id, client_secret, refresh_token
    url = "https://accounts.spotify.com/api/token"
    headers = {
        "Content-Type": "application/x-www-form-urlencoded"
    }
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": client_id,
        "client_secret": client_secret
    }
    try:
        r = requests.post(url, headers=headers, data=data, timeout=10)
        r.raise_for_status()
        res = r.json()
        refresh_token = res.get("refresh_token")
        return res
    except Exception as e:
        print(f"\n[ERROR] Failed to exchange code: {e}")
        if 'r' in locals() and r.text:
            print(f"Details: {r.text}")
        return None

def update_env_file(cid, secret, token):
    root = Path(__file__).resolve().parents[1]
    env_path = root / ".env"
    
    lines = []
    # Read existing lines if file exists
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            
    # Helper to check if a key exists
    keys_to_write = {
        "SPOTIFY_CLIENT_ID": cid,
        "SPOTIFY_CLIENT_SECRET": secret,
        "SPOTIFY_REFRESH_TOKEN": token
    }
    
    new_lines = []
    written_keys = set()
    
    for line in lines:
        stripped = line.strip()
        matched_key = None
        for key in keys_to_write:
            if stripped.startswith(f"{key}="):
                matched_key = key
                break
        if matched_key:
            new_lines.append(f"{matched_key}={keys_to_write[matched_key]}\n")
            written_keys.add(matched_key)
        else:
            new_lines.append(line)
            
    for key, val in keys_to_write.items():
        if key not in written_keys:
            # Add line endings if needed
            if new_lines and not new_lines[-1].endswith("\n"):
                new_lines.append("\n")
            new_lines.append(f"{key}={val}\n")
            
    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)
    print(f"\n[SUCCESS] Successfully updated .env file at {env_path}!")

def main():
    global client_id, client_secret, got_tokens
    
    print("=" * 60)
    print("                ATLAS SPOTIFY AUTHENTICATOR")
    print("=" * 60)
    print("Before starting, ensure you have:")
    print("  1. Created a Developer App at: https://developer.spotify.com/dashboard")
    print(f"  2. Added the redirect URI: {REDIRECT_URI} in your App Settings.")
    print("=" * 60)
    
    # Try reading from environment/existing .env first
    env_cid = os.getenv("SPOTIFY_CLIENT_ID", "")
    env_secret = os.getenv("SPOTIFY_CLIENT_SECRET", "")
    
    # Try loading from .env manually in case env is not loaded yet
    root = Path(__file__).resolve().parents[1]
    env_path = root / ".env"
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("SPOTIFY_CLIENT_ID="):
                    env_cid = line.strip().split("=", 1)[1]
                elif line.strip().startswith("SPOTIFY_CLIENT_SECRET="):
                    env_secret = line.strip().split("=", 1)[1]
                    
    client_id = input(f"Enter your Spotify Client ID [{env_cid}]: ").strip() or env_cid
    client_secret = input(f"Enter your Spotify Client Secret [{env_secret}]: ").strip() or env_secret
    
    if not client_id or not client_secret:
        print("[ERROR] Both Spotify Client ID and Client Secret are required.")
        sys.exit(1)
        
    # Generate auth URL
    auth_params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "show_dialog": "true"
    }
    auth_url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(auth_params)
    
    # Start temporary HTTP server
    server = HTTPServer(("127.0.0.1", PORT), CallbackHandler)
    print(f"\n[INFO] Starting local listener on {REDIRECT_URI}...")
    print("[INFO] Opening your browser for Spotify authentication...")
    
    # Open browser
    webbrowser.open(auth_url)
    
    # Run server until tokens are captured
    try:
        while not got_tokens:
            server.handle_request()
    except KeyboardInterrupt:
        print("\n[INFO] Aborted by user.")
        sys.exit(1)
        
    if refresh_token:
        print("\n" + "=" * 60)
        print("                    AUTHENTICATION RESULTS")
        print("=" * 60)
        print(f"SPOTIFY_CLIENT_ID={client_id}")
        print(f"SPOTIFY_CLIENT_SECRET={client_secret[:4]}..." + "*" * len(client_secret[4:]))
        print(f"SPOTIFY_REFRESH_TOKEN={refresh_token}")
        print("=" * 60)
        
        save = input("Do you want to save these credentials directly to your .env? (y/n): ").strip().lower()
        if save in ("y", "yes", ""):
            update_env_file(client_id, client_secret, refresh_token)
        else:
            print("\nCopy-paste the credentials above into your .env file manually.")
    else:
        print("\n[ERROR] Failed to obtain refresh token.")

if __name__ == "__main__":
    main()
