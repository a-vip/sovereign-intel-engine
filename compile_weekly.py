import os
import json
import requests
import re
import glob
import subprocess
from datetime import datetime
import vault_sync

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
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

def query_llm(prompt):
    """
    Primary LLM engine using the Gemini CLI via npx, passing prompt in stdin to avoid Windows command line character limits.
    """
    print("    [CLI] Invoking Gemini CLI fallback via npx stdin...")
    try:
        cmd = ["npx", "-y", "@google/gemini-cli", "-p", "Generate the briefing strictly based on the provided daily dossiers input."]
        result = subprocess.run(cmd, input=prompt, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True, encoding='utf-8')
        if result.returncode == 0:
            lines = result.stdout.strip().split("\n")
            filtered_lines = [l for l in lines if not l.startswith("Warning:") and not l.startswith("Ripgrep is") and not l.startswith("Success")]
            return "\n".join(filtered_lines).strip()
        else:
            print(f"    [CLI] Gemini CLI failed with code {result.returncode}: {result.stderr}")
    except Exception as e:
        print(f"    [!] Gemini CLI exception: {e}")

    # Fallback to standard HTTP Gemini API
    if GEMINI_KEY:
        models = ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash", "gemini-pro"]
        for model in models:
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
                response = requests.post(url, json=payload, headers=headers, timeout=25)
                if response.status_code == 200:
                    res_data = response.json()
                    return res_data['candidates'][0]['content']['parts'][0]['text']
            except Exception:
                pass
                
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
                timeout=20
            )
            if response.status_code == 200:
                return response.json()['choices'][0]['message']['content']
        except Exception:
            pass
    return None

def main():
    print("==================================================")
    print("      DEDICATED WEEKLY BRIEFING COMPILER          ")
    print("==================================================")
    
    dossier_dir = os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗞️_Daily_Radar") if os.path.exists(os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗞️_Daily_Radar")) else os.path.join(PARENT_DIR, "Automated_Intel_Dossiers", "🗞️_Daily_Radar")
    weekly_dir = os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️Weekly_Intel_Brief") if os.path.exists(os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️Weekly_Intel_Brief")) else os.path.join(PARENT_DIR, "Automated_Intel_Dossiers", "🗓️Weekly_Intel_Brief")
    backup_dir = os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️_Weekly_Briefings") if os.path.exists(os.path.join(SCRIPT_DIR, "Automated_Intel_Dossiers", "🗓️_Weekly_Briefings")) else os.path.join(PARENT_DIR, "Automated_Intel_Dossiers", "🗓️_Weekly_Briefings")
    
    for directory in [weekly_dir, backup_dir]:
        if not os.path.exists(directory):
            os.makedirs(directory)
            
    files = glob.glob(os.path.join(dossier_dir, "Daily_OSINT_Update_*.md"))
    files = sorted(files, reverse=True)
    
    recent_content = []
    scanned_dates = []
    for f in files[:7]:
        try:
            base = os.path.basename(f)
            date_str = base.replace("Daily_OSINT_Update_", "").replace(".md", "")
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
        
    combined_dossiers = "\n\n".join(recent_content)[:14000]
    today_str = datetime.now().strftime('%Y-%m-%d')
    print(f"[+] Compiling weekly brief for {today_str} based on daily dossiers from dates: {', '.join(scanned_dates)}")
    
    prompt = f"""You are a senior geopolitics and tech-militarism OSINT analyst.
Synthesize the following daily tactical dossiers from the past week into a professional, premium, high-impact Weekly Intelligence Briefing.

Focus strictly on:
1. Lethal Autonomous Weapons (LAWS) & Military AI development and battlefield deployments.
2. IHL/Humanitarian Law Violations & Tech Complicity (such as automated targeting, facial recognition, or drone networks deployed in conflict zones like Gaza, Ukraine, etc.).
3. ICC/ICJ/UN Legal filings, state policies, trade restrictions, and regulations friction regarding AI safety/defense.

Format the output strictly as a Markdown document with this exact frontmatter structure:
---
tags: [OSINT, LAWS, IHL, ICC, ICJ, Weekly_Briefing, Automated]
date: {today_str}
status: High-Priority
---
# ⚖️ Weekly Intelligence Briefing: International Law & Tech-Militarism

**Date:** {today_str}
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
    
    print("[+] Synthesizing briefing via AI...")
    brief_content = query_llm(prompt)
    if brief_content:
        # Clean frontmatter boundaries if nested
        if brief_content.startswith("```markdown"):
            brief_content = brief_content[11:].strip()
        if brief_content.startswith("```") and brief_content.endswith("```"):
            brief_content = brief_content[3:-3].strip()
            
        filename = f"Weekly_Intel_Brief_{today_str}.md"
        
        filepath = os.path.join(weekly_dir, filename)
        with open(filepath, 'w', encoding='utf-8') as out_f:
            out_f.write(brief_content)
        print(f"[SUCCESS] Weekly Briefing generated successfully: {filepath}")
        
        backup_path = os.path.join(backup_dir, filename)
        with open(backup_path, 'w', encoding='utf-8') as out_b:
            out_b.write(brief_content)
        print(f"[SUCCESS] Backup saved to 🗓️_Weekly_Briefings: {backup_path}")
        
        try:
            print("\n[+] Triggering full vault sync...")
            vault_sync.sync_vault()
        except Exception as e:
            print(f"[!] Error during vault sync: {e}")
    else:
        print("[!] LLM call returned no content. Check rate limits / connection.")

if __name__ == "__main__":
    main()
