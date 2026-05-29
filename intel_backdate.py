import os
import json
import feedparser
import sys
import requests
from datetime import datetime
from bs4 import BeautifulSoup
from email.utils import parsedate_to_datetime
import vault_sync

# Ensure stdout handles UTF-8 for emojis
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

# Configuration path
CONFIG_PATH = r'c:\AI_Workspace\Obsidian\Avi\intel_sources.json'
DASHBOARD_ENV = r'c:\AI_Workspace\Obsidian\Avi\sovereign-dashboard\.env'

def get_deepseek_key():
    if os.path.exists(DASHBOARD_ENV):
        try:
            with open(DASHBOARD_ENV, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('DEEPSEEK_API_KEY='):
                        return line.split('=')[1].strip()
        except:
            pass
    return None

DEEPSEEK_KEY = get_deepseek_key()

def load_config():
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading config: {e}")
        return None

def clean_html(html):
    if not html:
        return ""
    return BeautifulSoup(html, "lxml").get_text()

def is_published_on_date(published_str, target_date_str="2026-05-18"):
    if not published_str:
        return False
    try:
        dt = parsedate_to_datetime(published_str)
        return dt.strftime('%Y-%m-%d') == target_date_str
    except Exception:
        pass
    
    # Fallback to string matching
    if "18 May 2026" in published_str or "2026-05-18" in published_str or "18 May 26" in published_str:
        return True
    return False

def fetch_and_filter(config):
    findings = []
    keywords = [k.lower() for k in config.get('keywords', [])]
    target_date = "2026-05-18"
    
    for feed in config.get('rss_feeds', []):
        print(f"[+] Fetching: {feed['name']}...")
        try:
            parsed = feedparser.parse(feed['url'])
            for entry in parsed.entries:
                title = getattr(entry, 'title', '')
                summary = getattr(entry, 'summary', '')
                published_raw = getattr(entry, 'published', '')
                text = (title + " " + summary).lower()
                
                # Check keyword relevance AND date (2026-05-18)
                if any(keyword in text for keyword in keywords):
                    if is_published_on_date(published_raw, target_date):
                        findings.append({
                            'source': feed['name'],
                            'title': title,
                            'link': getattr(entry, 'link', ''),
                            'summary': clean_html(summary),
                            'published': published_raw
                        })
        except Exception as e:
            print(f" [!] Error fetching {feed['name']}: {e}")
            
    return findings

def geocode_findings(findings):
    if not DEEPSEEK_KEY:
        print("[!] No DeepSeek key found. Skipping AI geocoding.")
        return findings

    print(f"[+] Geocoding {len(findings)} items via DeepSeek AI...")
    geocoded = []
    
    for item in findings:
        prompt = f"Analyze this OSINT item: '{item['title']}. {item['summary'][:300]}'\nIdentify the primary location (City, Country) and provide its approximate decimal coordinates (latitude, longitude).\nReturn ONLY JSON: {{\"location\": \"City, Country\", \"lat\": 0.0, \"lon\": 0.0}}"
        
        try:
            response = requests.post(
                "https://api.deepseek.com/chat/completions",
                headers={"Authorization": f"Bearer {DEEPSEEK_KEY}", "Content-Type": "application/json"},
                json={
                    "model": "deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False
                },
                timeout=15
            )
            if response.status_code == 200:
                data = response.json()
                content = data['choices'][0]['message']['content']
                import re
                json_match = re.search(r'\{[\s\S]*\}', content)
                if json_match:
                    loc_data = json.loads(json_match.group(0))
                    item['location'] = loc_data.get('location', 'Global')
                    item['lat'] = loc_data.get('lat')
                    item['lon'] = loc_data.get('lon')
                    print(f"  [LOC] {item['title'][:40]}... -> {item['location']}", flush=True)
                else:
                    item['location'] = 'Global'
            else:
                item['location'] = 'Global'
        except Exception as e:
            item['location'] = 'Global'
            print(f"  [!] Geocoding error for {item['title'][:20]}: {e}")
        
        geocoded.append(item)
        
    return geocoded

def generate_dossier(findings, config):
    date_str = "2026-05-18"
    output_dir = config['output_paths']['dossier_dir']
    
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        
    filename = f"Daily_OSINT_Update_{date_str}.md"
    filepath = os.path.join(output_dir, filename)
    
    content = f"""---
tags: [OSINT, Daily_Radar, Automated]
date: {date_str}
status: Automated Fetch
---
# 📡 Daily Threat Radar: {date_str}

**Date:** {date_str}
**Type:** Automated 24-Hour Tactical OSINT Fetch

---

"""
    if not findings:
        content += "\n> [!NOTE]\n> No high-relevance events detected in the last 24 hours based on current keyword filters.\n"
    else:
        content += f"### 🔍 Detected Intelligence Items ({len(findings)})\n\n"
        for item in findings:
            content += f"#### 🔴 {item['title']}\n"
            content += f"* **Source:** {item['source']}\n"
            content += f"* **Published:** {item['published']}\n"
            content += f"* **Link:** [{item['link']}]({item['link']})\n"
            content += f"* **Brief Summary:** {item['summary'][:600].strip()}...\n"
            content += f"* **Editorial Action:** [ ] Draft Broadcast | [ ] Link to Graph\n\n"

    content += "\n---\n### 📝 Automation Metadata\n"
    content += f"* **Keywords Scanned:** {', '.join(config['keywords'])}\n"
    content += f"* **Sources Checked:** {len(config['rss_feeds'])}\n"

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)
    
    return filepath

def generate_broadcast_drafts(findings, config):
    queue_dir = config['output_paths']['broadcast_queue']
    if not os.path.exists(queue_dir):
        os.makedirs(queue_dir)

    for item in findings[:5]:
        date_str = "2026-05-18"
        safe_title = "".join([c if c.isalnum() else "_" for c in item['title'][:40]]).strip("_")
        filename = f"AUTO_DRAFT_{date_str}_{safe_title}.md"
        filepath = os.path.join(queue_dir, filename)
        
        post_content = f"""📢 AUTOMATED OSINT ALERT: {item['title']}

{item['summary'][:280].strip()}...

🔗 Full Report: {item['link']}

#OSINT #IHL #HumanRights #Transparency
"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(post_content)

def push_to_dashboard(findings, config):
    api_config = config.get('dashboard_api')
    
    static_data_dir = r"c:\AI_Workspace\Obsidian\Avi\sovereign-dashboard\public\data"
    try:
        if not os.path.exists(static_data_dir):
            os.makedirs(static_data_dir)
        static_file_path = os.path.join(static_data_dir, "events.json")
        
        existing_events = []
        if os.path.exists(static_file_path):
            try:
                with open(static_file_path, 'r', encoding='utf-8') as sf:
                    existing_events = json.load(sf)
            except:
                pass
        
        new_events = []
        for item in findings:
            event_id = "".join([c if c.isalnum() else "_" for c in (item['link'] + item['title'])]).strip("_")[:64]
            title_lower = item['title'].lower()
            summary_lower = item['summary'].lower()
            text_lower = title_lower + " " + summary_lower
            
            if any(k in text_lower for k in ["earthquake", "tsunami", "flood", "hurricane", "wildfire", "cyclone", "disaster", "seismic"]):
                category = "Disaster"
            elif any(k in text_lower for k in ["humanitarian", "refugee", "famine", "displacement", "hunger", "aid", "relief"]):
                category = "Humanitarian"
            elif any(k in text_lower for k in ["economic", "trade war", "sanction", "tariff", "inflation", "gdp", "market"]):
                category = "Economic"
            elif any(k in text_lower for k in ["surveillance", "palantir", "ice", "nest", "dhs", "facial recognition", "biometric", "spying", "espionage", "pegasus", "tracking", "monitoring"]):
                category = "Surveillance"
            elif any(k in text_lower for k in ["war", "rebel", "kill", "conflict", "bomb", "missile", "strike", "airstrike", "clash", "troops", "military"]):
                category = "Conflict"
            else:
                category = "Political"
                
            if any(k in title_lower for k in ["nuclear", "genocide", "massacre", "catastrophic", "emergency"]):
                severity = 5
            elif any(k in title_lower for k in ["kill", "dead", "atrocity", "death", "bomb", "strike", "destruction", "earthquake"]):
                severity = 4
            elif any(k in title_lower for k in ["warn", "threat", "tension", "sanction", "ban", "surveillance", "palantir", "ice"]):
                severity = 3
            elif any(k in title_lower for k in ["investigation", "exclusive", "report", "update"]):
                severity = 2
            else:
                severity = 1
            
            # Historical timestamp for 2026-05-18
            try:
                dt = parsedate_to_datetime(item['published'])
                timestamp_str = dt.isoformat()
            except:
                timestamp_str = "2026-05-18T12:00:00+00:00"
            
            new_events.append({
                "id": event_id,
                "title": item['title'],
                "url": item['link'],
                "source": item['source'],
                "timestamp": timestamp_str,
                "lat": item.get('lat'),
                "lon": item.get('lon'),
                "location": item.get('location'),
                "details": {"summary": item['summary']},
                "category": category,
                "severity": severity,
                "quality": 3
            })
            
        event_dict = {e['id']: e for e in existing_events}
        for e in new_events:
            event_dict[e['id']] = e
            
        with open(static_file_path, 'w', encoding='utf-8') as sf:
            json.dump(list(event_dict.values()), sf, indent=2, ensure_ascii=False)
        print(f"[SUCCESS] Local static database updated with {len(new_events)} events.")
    except Exception as e:
        print(f"[WARNING] Could not save to local static dashboard: {e}")

    if not api_config or not api_config.get('url'):
        print("[!] Dashboard API not configured. Skipping push.")
        return

    print(f"[+] Pushing {len(findings)} events to Sovereign Dashboard...")
    
    payload = {
        "events": [
            {
                "title": item['title'],
                "url": item['link'],
                "source": item['source'],
                "timestamp": new_events[i]["timestamp"] if i < len(new_events) else "2026-05-18T12:00:00+00:00",
                "lat": item.get('lat'),
                "lon": item.get('lon'),
                "location": item.get('location'),
                "details": {"summary": item['summary']}
            }
            for i, item in enumerate(findings)
        ]
    }
    
    headers = {
        "Authorization": f"Bearer {api_config['token']}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(api_config['url'], json=payload, headers=headers, timeout=10)
        if response.status_code == 200:
            print(f"[SUCCESS] Dashboard updated: {response.json().get('count')} events ingested.")
        else:
            print(f"[ERROR] Dashboard update failed: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"[ERROR] Failed to connect to dashboard: {e}")

def main():
    print("==================================================")
    print("      OSINT HISTORICAL GENERATION: 2026-05-18     ")
    print("==================================================")
    
    config = load_config()
    if not config:
        return

    findings = fetch_and_filter(config)
    print(f"\n[+] Total high-relevance items found for 2026-05-18: {len(findings)}")
    
    if findings:
        findings = geocode_findings(findings)
    
    try:
        dossier_path = generate_dossier(findings, config)
        print(f"[+] Dossier generated successfully: {dossier_path}")
    except Exception as e:
        print(f"[!] Error generating dossier: {e}")
    
    if findings:
        try:
            generate_broadcast_drafts(findings, config)
            print(f"[+] {min(len(findings), 5)} broadcast drafts added to queue.")
        except Exception as e:
            print(f"[!] Error generating broadcast drafts: {e}")
            
        try:
            push_to_dashboard(findings, config)
        except Exception as e:
            print(f"[!] Error pushing to dashboard: {e}")
            
        try:
            print("\n[+] Triggering full vault sync...")
            vault_sync.sync_vault()
        except Exception as e:
            print(f"[!] Error during vault sync: {e}")
    
    print("\n[COMPLETE] Historical run for 2026-05-18 finished.")

if __name__ == "__main__":
    main()
