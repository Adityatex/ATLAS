import os
import sys
import requests
import json
import re

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Load .env manually to ensure we have GOOGLE_API_KEY
from main import _load_env
_load_env()

def _parse_iso8601_duration(duration_str):
    pattern = re.compile(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?')
    match = pattern.match(duration_str)
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds

def _format_published_at(published_at_str):
    try:
        from datetime import datetime, timezone
        dt = datetime.strptime(published_at_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        diff = now - dt
        
        if diff.days > 365:
            years = diff.days // 365
            return f"{years} year{'s' if years > 1 else ''} ago"
        if diff.days > 30:
            months = diff.days // 30
            return f"{months} month{'s' if months > 1 else ''} ago"
        if diff.days > 7:
            weeks = diff.days // 7
            return f"{weeks} week{'s' if weeks > 1 else ''} ago"
        if diff.days > 0:
            return f"{diff.days} day{'s' if diff.days > 1 else ''} ago"
        
        hours = diff.seconds // 3600
        if hours > 0:
            return f"{hours} hour{'s' if hours > 1 else ''} ago"
        
        minutes = diff.seconds // 60
        if minutes > 0:
            return f"{minutes} minute{'s' if minutes > 1 else ''} ago"
        
        return "just now"
    except Exception:
        return "recently"

def youtube_api_fallback(channel_name):
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("No GOOGLE_API_KEY found in environment.")
        return None
    
    try:
        search_url = "https://www.googleapis.com/youtube/v3/search"
        
        # Step 1: Search for channel
        params = {
            "part": "snippet",
            "q": channel_name,
            "type": "channel",
            "maxResults": 1,
            "key": api_key
        }
        r = requests.get(search_url, params=params, timeout=10)
        r.raise_for_status()
        res = r.json()
        items = res.get("items", [])
        
        channel_id = None
        if items:
            channel_id = items[0]["id"]["channelId"]
            print(f"Found channelId '{channel_id}' for '{channel_name}'")
        else:
            print(f"No channel items found for '{channel_name}', searching videos directly")
            params = {
                "part": "snippet",
                "q": channel_name,
                "type": "video",
                "order": "date",
                "maxResults": 5,
                "key": api_key
            }
            r = requests.get(search_url, params=params, timeout=10)
            r.raise_for_status()
            res = r.json()
            items = res.get("items", [])
        
        # Step 2: Fetch latest videos from channelId
        if channel_id:
            params = {
                "part": "snippet",
                "channelId": channel_id,
                "order": "date",
                "type": "video",
                "maxResults": 5,
                "key": api_key
            }
            r = requests.get(search_url, params=params, timeout=10)
            r.raise_for_status()
            res = r.json()
            items = res.get("items", [])
        
        if not items:
            print("No videos found.")
            return None
        
        # Step 3: Fetch video details to verify duration
        video_ids = [item["id"]["videoId"] for item in items if "videoId" in item.get("id", {})]
        if not video_ids:
            return None
            
        videos_url = "https://www.googleapis.com/youtube/v3/videos"
        params = {
            "part": "contentDetails,snippet",
            "id": ",".join(video_ids),
            "key": api_key
        }
        r = requests.get(videos_url, params=params, timeout=10)
        r.raise_for_status()
        details = r.json().get("items", [])
        
        for video in details:
            duration_str = video["contentDetails"]["duration"]
            duration_sec = _parse_iso8601_duration(duration_str)
            if duration_sec < 60:
                print(f"Disqualifying Short '{video['snippet']['title']}' (duration: {duration_sec}s)")
                continue
            
            title = video["snippet"]["title"]
            video_url = f"https://www.youtube.com/watch?v={video['id']}"
            thumbnail = video["snippet"].get("thumbnails", {}).get("high", {}).get("url", "")
            relative_time = _format_published_at(video["snippet"]["publishedAt"])
            
            return {
                "title": title,
                "url": video_url,
                "thumbnail": thumbnail,
                "relativeTime": relative_time
            }
            
    except Exception as e:
        print(f"API Fallback failed with error: {e}")
        
    return None

if __name__ == "__main__":
    print("Testing API Fallback for 'Donut'...")
    res = youtube_api_fallback("Donut")
    print(f"Result for 'Donut': {json.dumps(res, indent=2)}")
    
    print("\nTesting API Fallback for 'Donut Media'...")
    res_media = youtube_api_fallback("Donut Media")
    print(f"Result for 'Donut Media': {json.dumps(res_media, indent=2)}")
