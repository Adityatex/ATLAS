import os
import sys
import base64
import urllib.parse
import webbrowser
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler

CLIENT_ID = "32578b323baa4c8597f2d664b5e96fdf"
CLIENT_SECRET = "902c9f629923476daf515ff0f73ef0f7"
REDIRECT_URI = "http://127.0.0.1:8888/callback"

SCOPES = (
    "user-read-playback-state user-modify-playback-state user-read-currently-playing "
    "app-remote-control streaming playlist-read-private playlist-read-collaborative "
    "user-library-modify user-library-read"
)

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"

class RequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(query)
        
        self.send_response(200)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        
        if 'code' in params:
            code = params['code'][0]
            self.server.auth_code = code
            self.wfile.write(b"Success! You can close this window and return to ATLAS.")
        else:
            self.wfile.write(b"Error: No code found in the callback URL.")

def run_auth_flow():
    params = {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
    }
    url = f"{AUTH_URL}?{urllib.parse.urlencode(params)}"
    
    try:
        server = HTTPServer(('127.0.0.1', 8888), RequestHandler)
    except Exception as e:
        print(f"Failed to start server on port 8888. {e}")
        sys.exit(1)
        
    print("Opening browser for Spotify authentication...")
    print(f"If it doesn't open, manually go to: {url}")
    webbrowser.open(url)
    
    print("Waiting for callback on http://127.0.0.1:8888/callback...")
    server.handle_request()
    
    if not hasattr(server, 'auth_code'):
        print("Failed to get authorization code.")
        sys.exit(1)
        
    code = server.auth_code
    
    auth_header = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    resp = requests.post(
        TOKEN_URL,
        headers={"Authorization": f"Basic {auth_header}"},
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI
        }
    )
    
    if resp.status_code != 200:
        print(f"Failed to get token: {resp.text}")
        sys.exit(1)
        
    data = resp.json()
    new_refresh = data.get("refresh_token")
    if not new_refresh:
        print("No refresh token received in response!")
        sys.exit(1)
        
    print("\n--- NEW REFRESH TOKEN RECEIVED ---")
    
    env_path = ".env"
    if os.path.exists(env_path):
        with open(env_path, "r") as f:
            lines = f.readlines()
            
        with open(env_path, "w") as f:
            for line in lines:
                if line.startswith("SPOTIFY_REFRESH_TOKEN="):
                    f.write(f"SPOTIFY_REFRESH_TOKEN={new_refresh}\n")
                else:
                    f.write(line)
        print("Successfully updated .env with the new SPOTIFY_REFRESH_TOKEN!")
    else:
        print(f"No .env file found. Your new token is: {new_refresh}")

if __name__ == "__main__":
    run_auth_flow()
