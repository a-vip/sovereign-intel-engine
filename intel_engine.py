import os
import json
import feedparser
import sys
import requests
import re
import socket
import time
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import vault_sync

# Set global socket timeout to 10 seconds to prevent feedparser from hanging indefinitely
socket.setdefaulttimeout(10)

# Ensure stdout handles UTF-8 for emojis
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

# Configuration paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
CONFIG_PATH = os.path.join(SCRIPT_DIR, 'intel_sources.json') if os.path.exists(os.path.join(SCRIPT_DIR, 'intel_sources.json')) else os.path.join(PARENT_DIR, 'intel_sources.json')
DASHBOARD_ENV = os.path.join(SCRIPT_DIR, 'sovereign-dashboard', '.env') if os.path.exists(os.path.join(SCRIPT_DIR, 'sovereign-dashboard', '.env')) else os.path.join(PARENT_DIR, 'sovereign-dashboard', '.env')

def get_env_keys():
    deepseek_key = None
    gemini_key = None
    if os.path.exists(DASHBOARD_ENV):
        try:
            with open(DASHBOARD_ENV, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('DEEPSEEK_API_KEY='):
                        deepseek_key = line.split('=')[1].strip()
                    elif line.startswith('GEMINI_API_KEY='):
                        gemini_key = line.split('=')[1].strip()
        except:
            pass
    return deepseek_key, gemini_key

DEEPSEEK_KEY, GEMINI_KEY = get_env_keys()

# Cache successful model globally
ACTIVE_GEMINI_MODEL = "gemini-3.5-flash"

def query_llm(prompt):
    """
    Queries Gemini API, falling back across different models in case of 429 or other errors,
    and falls back to DeepSeek if configured.
    """
    global ACTIVE_GEMINI_MODEL
    
    candidate_models = ["gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-3.1-pro-preview", "gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"]
    
    # Try starting with the cached active model if it is set
    if ACTIVE_GEMINI_MODEL and ACTIVE_GEMINI_MODEL in candidate_models:
        candidate_models.remove(ACTIVE_GEMINI_MODEL)
        candidate_models.insert(0, ACTIVE_GEMINI_MODEL)
        
    if GEMINI_KEY:
        for model in candidate_models:
            for attempt in range(2): # Max 1 retry per model if it's 429
                try:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_KEY}"
                    headers = {"Content-Type": "application/json"}
                    payload = {
                        "contents": [
                            {
                                "parts": [
                                    {
                                        "text": prompt
                                    }
                                ]
                            }
                        ]
                    }
                    response = requests.post(url, json=payload, headers=headers, timeout=15)
                    if response.status_code == 200:
                        res_data = response.json()
                        ACTIVE_GEMINI_MODEL = model # cache successful model
                        return res_data['candidates'][0]['content']['parts'][0]['text']
                    elif response.status_code == 429:
                        print(f"    [!] Gemini model {model} hit rate limit (429). Retrying in 5s...", flush=True)
                        time.sleep(5)
                    else:
                        print(f"    [!] Gemini model {model} returned status {response.status_code}. Trying next model...", flush=True)
                        break
                except Exception as e:
                    print(f"    [!] Error querying {model}: {e}. Trying next model...", flush=True)
                    break
                
    # Fallback to DeepSeek only if key exists (but usually skipped due to 402)
    if DEEPSEEK_KEY:
        try:
            response = requests.post(
                "https://api.deepseek.com/chat/completions",
                headers={"Authorization": f"Bearer {DEEPSEEK_KEY}", "Content-Type": "application/json"},
                json={
                    "model": "deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False
                },
                timeout=10
            )
            if response.status_code == 200:
                return response.json()['choices'][0]['message']['content']
        except Exception:
            pass
            
    return None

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

def is_ai_relevance(title, summary):
    """
    Applies a strict double-filter for AI governance/automated warfare
    and blocks irrelevant sports, gossip, and entertainment.
    """
    title_lower = title.lower()
    summary_lower = summary.lower()
    text_lower = title_lower + " " + summary_lower
    
    # 1. Strict sports, entertainment, and trivia blocklist
    sports_blocklist = r"(cricket|football|soccer|baseball|rugby|tennis|olympics|stadium|batting|bowler|innings|celebrity|hollywood|bollywood|pop star|concert|album|actors|actress|theatre|box office|super bowl|ipl match|championship|premier league|tournament|cricket match)"
    if re.search(sports_blocklist, text_lower):
        return False
        
    # 2. Positive AI governance, autonomous weapons, tech complicity, and high-fidelity surveillance terms
    ai_regex = r"\b(artificial intelligence|ai|autonomous weapon|autonomous weapons|drone|drones|military ai|surveillance|facial recognition|biometric|biometrics|cyber|killer robot|killer robots|robotics|robotic|algorithm|algorithmic|automated|governance|nimbus|palantir|surveillance tech|biometric scan|biometric checks|biometrics scan|biometrics check|biometric scanner|gps jamming|gps jam|jamming|ads-b|cyberwar|cyberattack|hacker|hackers)\b"
    return bool(re.search(ai_regex, text_lower))

def fetch_and_filter(config):
    findings = []
    keywords = [k.lower() for k in config.get('keywords', [])]
    
    # 1. Fetch RSS feeds
    for feed in config.get('rss_feeds', []):
        print(f"[+] Fetching RSS: {feed['name']}...")
        try:
            parsed = feedparser.parse(feed['url'])
            for entry in parsed.entries:
                title = getattr(entry, 'title', '')
                summary = getattr(entry, 'summary', '')
                text = (title + " " + summary).lower()
                
                # Check keyword match AND strict AI relevance
                if any(keyword in text for keyword in keywords):
                    if is_ai_relevance(title, summary):
                        published_str = datetime.now().isoformat() + "Z"
                        if hasattr(entry, 'published_parsed') and entry.published_parsed:
                            try:
                                published_str = datetime(*entry.published_parsed[:6]).isoformat() + "Z"
                            except Exception:
                                pass
                        elif hasattr(entry, 'published') and entry.published:
                            published_str = entry.published

                        findings.append({
                            'source': feed['name'],
                            'title': title,
                            'link': getattr(entry, 'link', ''),
                            'summary': clean_html(summary),
                            'published': published_str
                        })
        except socket.timeout:
            print(f" [!] Timeout fetching {feed['name']}. Skipping to avoid hanging.")
        except Exception as e:
            print(f" [!] Error fetching {feed['name']}: {e}")
            
    # 2. Fetch GDELT to maximize automated coverage and fill in missed gaps
    try:
        gdelt_findings = fetch_gdelt("24h")
        for item in gdelt_findings:
            # Check duplicate by link
            if not any(f['link'] == item['link'] for f in findings):
                if is_ai_relevance(item['title'], item['summary']):
                    findings.append(item)
    except Exception as e:
        print(f" [!] GDELT supplemental fetch skipped: {e}")
            
    return findings

def fetch_gdelt(timespan="24h", start_date=None, end_date=None):
    if start_date and end_date:
        print(f"[+] Fetching GDELT OSINT signals from {start_date} to {end_date}...")
    else:
        print(f"[+] Fetching GDELT OSINT signals for the last {timespan}...")
    main_query = '("autonomous weapons" OR "military AI" OR "facial recognition" OR "surveillance" OR Palantir)'
    
    params = {
        'query': main_query,
        'mode': 'artlist',
        'maxrecords': 150,
        'format': 'json',
        'sourcelang': 'english'
    }
    if start_date and end_date:
        params['startdatetime'] = start_date.replace("-", "") + "000000"
        params['enddatetime'] = end_date.replace("-", "") + "235959"
    else:
        params['timespan'] = timespan
    
    findings = []
    response = None
    data = None
    for attempt in range(3):
        try:
            response = requests.get("https://api.gdeltproject.org/api/v2/doc/doc", params=params, timeout=35)
            if response.status_code == 200:
                try:
                    data = response.json()
                    break # Success and valid JSON!
                except Exception as parse_err:
                    print(f" [!] GDELT returned 200 but invalid JSON: {parse_err}. Retrying in 5s... (Attempt {attempt+1}/3)", flush=True)
                    time.sleep(5)
            elif response.status_code == 429:
                print(f" [!] GDELT returned 429 (Rate Limit). Retrying in {5 * (attempt + 1)}s... (Attempt {attempt+1}/3)", flush=True)
                time.sleep(5 * (attempt + 1))
            else:
                print(f" [!] GDELT returned status code {response.status_code}. Retrying in 3s...", flush=True)
                time.sleep(3)
        except (requests.exceptions.Timeout, socket.timeout):
            print(f" [!] GDELT fetch timeout on attempt {attempt+1}/3. Retrying in 2s...", flush=True)
            time.sleep(2)
        except Exception as e:
            print(f" [!] GDELT fetch exception on attempt {attempt+1}/3: {e}. Retrying in 2s...", flush=True)
            time.sleep(2)
            
    if data:
        try:
            articles = data.get('articles', [])
            for a in articles:
                title = a.get('title', 'Untitled')
                ts = a.get('seendate', '')
                if ts and len(ts) == 14 and ts.isdigit():
                    ts_formatted = f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}T{ts[8:10]}:{ts[10:12]}:{ts[12:14]}Z"
                else:
                    ts_formatted = (start_date + "T12:00:00Z") if start_date else (datetime.now().isoformat() + "Z")
                findings.append({
                    'source': a.get('domain', 'GDELT Geopolitics'),
                    'title': title,
                    'link': a.get('url', ''),
                    'summary': title,
                    'published': ts_formatted
                })
        except Exception as e:
            print(f" [!] Error processing GDELT articles: {e}", flush=True)
    elif response:
        print(f" [!] GDELT fetch failed with status code {response.status_code} after retries.", flush=True)
    else:
        print(" [!] GDELT fetch failed with no response after retries.", flush=True)
    return findings

def geocode_findings(findings):
    if not GEMINI_KEY and not DEEPSEEK_KEY:
        print("[!] No LLM key found. Skipping AI geocoding.")
        return findings

    print(f"[+] Geocoding {len(findings)} items via AI...")
    geocoded = []
    
    for idx, item in enumerate(findings):
        print(f"  [{idx+1}/{len(findings)}] Geocoding: {item['title'][:50]}...", flush=True)
        prompt = f"Analyze this OSINT item: '{item['title']}. {item['summary'][:300]}'\nIdentify the primary location (City, Country) and provide its approximate decimal coordinates (latitude, longitude).\nReturn ONLY JSON: {{\"location\": \"City, Country\", \"lat\": 0.0, \"lon\": 0.0}}"
        
        response_text = query_llm(prompt)
        if response_text:
            try:
                json_match = re.search(r'\{[\s\S]*\}', response_text)
                if json_match:
                    loc_data = json.loads(json_match.group(0))
                    item['location'] = loc_data.get('location', 'Global')
                    item['lat'] = loc_data.get('lat')
                    item['lon'] = loc_data.get('lon')
                    print(f"    -> [LOC] {item['location']} ({item['lat']}, {item['lon']})", flush=True)
                else:
                    item['location'] = 'Global'
                    print(f"    -> [FALLBACK] Global (No JSON found)", flush=True)
            except Exception as e:
                item['location'] = 'Global'
                print(f"    -> [FALLBACK] Global (JSON Parse Error: {e})", flush=True)
        else:
            item['location'] = 'Global'
            print(f"    -> [FALLBACK] Global (No LLM response)", flush=True)
        
        geocoded.append(item)
        
        # Proactively sleep 4 seconds between geocoding requests to stay completely under Gemini's 15 RPM free tier rate limit
        if idx < len(findings) - 1:
            time.sleep(4)
        
    return geocoded

def generate_dossier(findings, config, target_date=None):
    date_str = target_date or datetime.now().strftime('%Y-%m-%d')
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

def generate_broadcast_drafts(findings, config, target_date=None):
    queue_dir = config['output_paths']['broadcast_queue']
    if not os.path.exists(queue_dir):
        os.makedirs(queue_dir)

    date_str = target_date or datetime.now().strftime('%Y-%m-%d')
    for item in findings[:5]:
        safe_title = "".join([c if c.isalnum() else "_" for c in item['title'][:40]]).strip("_")
        filename = f"AUTO_DRAFT_{date_str}_{safe_title}.md"
        filepath = os.path.join(queue_dir, filename)
        
        post_content = f"""📢 AUTOMATED OSINT ALERT: {item['title']}

{item['summary'][:280].strip()}...

🔗 Full Report: {item['link']}

#OSINT #IHL #HumanRights #Transparency #AIGovernance
"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(post_content)

def push_to_dashboard(findings, config, target_date=None):
    api_config = config.get('dashboard_api')
    run_date = target_date or datetime.now().strftime('%Y-%m-%d')
    
    static_data_dir = os.path.join(SCRIPT_DIR, "sovereign-dashboard", "public", "data") if os.path.exists(os.path.join(SCRIPT_DIR, "sovereign-dashboard", "public", "data")) else os.path.join(PARENT_DIR, "sovereign-dashboard", "public", "data")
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
            
            # Category classifications
            if any(k in text_lower for k in ["surveillance", "palantir", "ice", "nest", "dhs", "facial recognition", "biometric", "spying", "espionage", "pegasus", "tracking", "monitoring"]):
                category = "Surveillance"
            elif any(k in text_lower for k in ["war", "rebel", "kill", "conflict", "bomb", "missile", "strike", "airstrike", "clash", "troops", "military", "autonomous weapon", "laws"]):
                category = "Conflict"
            elif any(k in text_lower for k in ["humanitarian", "refugee", "famine", "displacement", "hunger", "aid", "relief"]):
                category = "Humanitarian"
            elif any(k in text_lower for k in ["economic", "trade war", "sanction", "tariff", "inflation", "gdp", "market"]):
                category = "Economic"
            else:
                category = "Political"
                
            # Severity mapping (1-5)
            if any(k in title_lower for k in ["nuclear", "genocide", "massacre", "catastrophic", "emergency"]):
                severity = 5
            elif any(k in title_lower for k in ["kill", "dead", "atrocity", "death", "bomb", "strike", "destruction"]):
                severity = 4
            elif any(k in title_lower for k in ["warn", "threat", "tension", "sanction", "ban", "surveillance", "palantir"]):
                severity = 3
            elif any(k in title_lower for k in ["investigation", "exclusive", "report", "update"]):
                severity = 2
            else:
                severity = 1
            
            new_events.append({
                "id": event_id,
                "title": item['title'],
                "url": item['link'],
                "source": item['source'],
                "timestamp": item.get('published') or datetime.now().isoformat(),
                "lat": item.get('lat'),
                "lon": item.get('lon'),
                "location": item.get('location') or 'Global',
                "details": {"summary": item['summary']},
                "category": category,
                "severity": severity,
                "quality": 3
            })
            
        # Deduplicate using id
        event_dict = {e['id']: e for e in existing_events}
        for e in new_events:
            event_dict[e['id']] = e
            
        # Write back to file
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
                "timestamp": item.get('published') or datetime.now().isoformat(),
                "lat": item.get('lat'),
                "lon": item.get('lon'),
                "location": item.get('location') or 'Global',
                "details": {"summary": item['summary']}
            }
            for item in findings
        ]
    }
    
    headers = {
        "Authorization": f"Bearer {api_config['token']}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(api_config['url'], json=payload, headers=headers, timeout=15)
        if response.status_code == 200:
            print(f"[SUCCESS] Dashboard updated: {response.json().get('count')} events ingested.")
        else:
            print(f"[ERROR] Dashboard update failed: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"[ERROR] Failed to connect to dashboard: {e}")

def generate_weekly_briefing(target_date=None):
    """
    Reads the daily dossiers from the last 7 days, compiles the findings,
    and calls AI to synthesize a premium Weekly Intelligence Briefing.
    """
    print("\n==================================================")
    print("       WEEKLY INTEL COMPILER: AI SYNTHESIS        ")
    print("==================================================")
    
    dossier_dir = os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗞️_Daily_Radar") if os.path.exists(os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗞️_Daily_Radar")) else os.path.join(PARENT_DIR, "Automated_Intel_Dossiers", "🗞️_Daily_Radar")
    weekly_dir = os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️Weekly_Intel_Brief") if os.path.exists(os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️Weekly_Intel_Brief")) else os.path.join(PARENT_DIR, "Automated_Intel_Dossiers", "🗓️Weekly_Intel_Brief")
    backup_dir = os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️_Weekly_Briefings") if os.path.exists(os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️_Weekly_Briefings")) else os.path.join(PARENT_DIR, "Automated_Intel_Dossiers", "🗓️_Weekly_Briefings")
    
    for directory in [weekly_dir, backup_dir]:
        if not os.path.exists(directory):
            os.makedirs(directory)
            
    if not GEMINI_KEY and not DEEPSEEK_KEY:
        print("[!] No LLM key found. Skipping weekly briefing generation.")
        return
        
    run_date_str = target_date or datetime.now().strftime('%Y-%m-%d')
    import glob
    files = glob.glob(os.path.join(dossier_dir, "Daily_OSINT_Update_*.md"))
    
    # Filter files to those on or before run_date_str
    eligible_files = []
    for f in files:
        base = os.path.basename(f)
        date_str = base.replace("Daily_OSINT_Update_", "").replace(".md", "")
        if date_str <= run_date_str:
            eligible_files.append((date_str, f))
            
    eligible_files = sorted(eligible_files, key=lambda x: x[0], reverse=True)
    
    recent_content = []
    scanned_dates = []
    for date_str, f in eligible_files[:7]:
        try:
            scanned_dates.append(date_str)
            with open(f, 'r', encoding='utf-8') as file_obj:
                lines = file_obj.readlines()
                content_body = "".join(lines[6:]) # skip frontmatter
                recent_content.append(f"### Daily Dossier {date_str}\n{content_body}")
        except Exception as e:
            print(f"[!] Error reading daily dossier {f}: {e}")
            
    if not recent_content:
        print("[!] No daily dossiers found to compile.")
        return
        
    combined_dossiers = "\n\n".join(recent_content)[:14000] # Limit context size safely
    
    print(f"[+] Compiling weekly brief for {run_date_str} based on {len(scanned_dates)} daily dossiers ({', '.join(scanned_dates)})...")
    
    prompt = f"""You are a senior geopolitics and tech-militarism OSINT analyst.
Synthesize the following daily tactical dossiers from the past week into a professional, premium, high-impact Weekly Intelligence Briefing.

Focus strictly on:
1. Lethal Autonomous Weapons (LAWS) & Military AI development and battlefield deployments.
2. IHL/Humanitarian Law Violations & Tech Complicity (such as automated targeting, facial recognition, or drone networks deployed in conflict zones like Gaza, Ukraine, etc.).
3. ICC/ICJ/UN Legal filings, state policies, trade restrictions, and regulations friction regarding AI safety/defense.

Format the output strictly as a Markdown document with this exact frontmatter structure:
---
tags: [OSINT, LAWS, IHL, ICC, ICJ, Weekly_Briefing, Automated]
date: {run_date_str}
status: High-Priority
---
# ⚖️ Weekly Intelligence Briefing: International Law & Tech-Militarism

**Date:** {run_date_str}
**Status:** High-Priority Dossier Update
**Subject:** [Provide a brief, compelling summary of key topics of the week]

### 🤖 1. Lethal Autonomous Weapons (LAWS) & Military AI
[Write a 2-3 paragraph professional analysis of autonomous weapons development, drone systems, AI integration into command structures, or field reports from the dossiers.]

### 🏥 2. IHL Violations & Digital Surveillance
[Write a 2-3 paragraph analysis of IHL violations, tech complicity, Project Nimbus, Palantir, border surveillance, or biometrics from the dossiers.]

### ⚖️ 3. Legal & Policy Frontiers (ICC, ICJ, UN GGE, AI Regulations)
[Write a 2-3 paragraph analysis of the latest legal filings, global interventions, UN regulations, and state policies from the dossiers.]

---

### 🧠 Strategic Analysis for your Dossiers
[Write a 1-2 paragraph critical strategic analysis or forecast of where technology and law are colliding.]

> [!IMPORTANT]
> **Data-Point for your Sovereign Algorithms project:** [Write a highly relevant, concluding strategic insight about algorithms, military automation, and meaningful human control.]

DO NOT include conversational filler, notes, or introductions outside of the Markdown block.

Dossiers to synthesize:
{combined_dossiers}
"""
    
    brief_content = query_llm(prompt)
    if brief_content:
        if brief_content.startswith("```markdown"):
            brief_content = brief_content[11:].strip()
        if brief_content.startswith("```") and brief_content.endswith("```"):
            brief_content = brief_content[3:-3].strip()
            
        filename = f"Weekly_Intel_Brief_{run_date_str}.md"
        filepath = os.path.join(weekly_dir, filename)
        with open(filepath, 'w', encoding='utf-8') as out_f:
            out_f.write(brief_content)
        print(f"[SUCCESS] Weekly Briefing generated successfully: {filepath}")
        
        # Save backup to 🗓️_Weekly_Briefings folder as well
        backup_path = os.path.join(backup_dir, filename)
        with open(backup_path, 'w', encoding='utf-8') as out_b:
            out_b.write(brief_content)
        print(f"[SUCCESS] Backup saved to 🗓️_Weekly_Briefings: {backup_path}")
    else:
        print("[!] LLM call returned no content for weekly Briefing.")

def main():
    print("==================================================")
    print("          INTEL ENGINE: OSINT AUTOMATION          ")
    print("==================================================")
    
    config = load_config()
    if not config:
        return

    # Check for historical backfill date arguments or weekly triggers
    target_date = None
    run_weekly = False
    
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            if arg == "--weekly":
                run_weekly = True
            elif re.match(r"^\d{4}-\d{2}-\d{2}$", arg):
                target_date = arg

    if target_date:
        print(f"[+] BACKFILL MODE ACTIVE: Targeting historical date {target_date}")
        # Fetch GDELT for that historical date specifically
        findings = fetch_gdelt(start_date=target_date, end_date=target_date)
        
        # Filter GDELT items precisely published on that date
        filtered_findings = []
        for item in findings:
            if target_date in item['published']:
                if is_ai_relevance(item['title'], item['summary']):
                    filtered_findings.append(item)
        findings = filtered_findings
        print(f"[+] Found {len(findings)} matching items for {target_date}")
    else:
        findings = fetch_and_filter(config)
        print(f"\n[+] Total high-relevance items found: {len(findings)}")
        
    if findings:
        # Geocode to get coordinates for the map
        findings = geocode_findings(findings)
    
    try:
        dossier_path = generate_dossier(findings, config, target_date=target_date)
        print(f"[+] Dossier generated successfully: {dossier_path}")
    except Exception as e:
        print(f"[!] Error generating dossier: {e}")
    
    if findings:
        try:
            generate_broadcast_drafts(findings, config, target_date=target_date)
            print(f"[+] {min(len(findings), 5)} broadcast drafts added to queue.")
        except Exception as e:
            print(f"[!] Error generating broadcast drafts: {e}")
            
        try:
            push_to_dashboard(findings, config, target_date=target_date)
        except Exception as e:
            print(f"[!] Error pushing to dashboard: {e}")
            
    # Trigger weekly synthesis if requested or if it's Sunday (day 6 of the week)
    is_sunday = datetime.now().weekday() == 6
    if run_weekly or is_sunday or target_date:
        # We also trigger weekly briefings compile
        generate_weekly_briefing(target_date=target_date)

    # Sync all generated files to cloud dashboard
    try:
        print("\n[+] Triggering full vault sync...")
        vault_sync.sync_vault()
    except Exception as e:
        print(f"[!] Error during vault sync: {e}")
    
    print("\n[COMPLETE] Automation cycle finished.")

if __name__ == "__main__":
    main()
