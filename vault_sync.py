import os
import requests
import json
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
VAULT_PATH = SCRIPT_DIR if os.path.exists(os.path.join(SCRIPT_DIR, 'Automated_Intel_Dossiers')) else PARENT_DIR
DASHBOARD_URL = "https://app.sovdash.com/api/vault"
TOKEN = os.getenv("DASHBOARD_API_TOKEN", "v_intel_bc325a17")

# Folders to monitor for the dashboard
FOLDERS_TO_SYNC = [
    'Automated_Intel_Dossiers',
    'LAWS_Archive',
    'State_Violations_Tracker',
    'Advocacy_Outbound'
]

def sync_vault():
    documents = []
    
    print(f"[*] Scanning vault at {VAULT_PATH}...")
    
    for folder in FOLDERS_TO_SYNC:
        full_folder_path = os.path.join(VAULT_PATH, folder)
        if not os.path.exists(full_folder_path):
            continue
            
        print(f" [+] Indexing: {folder}")
        for root, dirs, files in os.walk(full_folder_path):
            for file in files:
                if file.endswith('.md'):
                    filepath = os.path.join(root, file)
                    rel_path = os.path.relpath(filepath, VAULT_PATH)
                    
                    try:
                        with open(filepath, 'r', encoding='utf-8') as f:
                            content = f.read()
                            
                        # Basic metadata extraction
                        title = file.replace('.md', '').replace('_', ' ')
                        # Clean up emojis from title if needed (dashboard handles it usually)
                        
                        preview = content[:500].strip()
                        
                        # Determine threat level
                        threat_level = "low"
                        lower_content = content.lower()
                        if any(k in lower_content for k in ["critical", "war crime", "violation", "alert"]):
                            threat_level = "critical"
                        elif any(k in lower_content for k in ["high", "active", "deployed"]):
                            threat_level = "high"
                        elif "medium" in lower_content:
                            threat_level = "medium"

                        documents.append({
                            "id": rel_path.replace(os.sep, '__').replace('.md', ''),
                            "title": title,
                            "filename": file,
                            "relativePath": rel_path,
                            "category": folder,
                            "content": content,
                            "preview": preview,
                            "tags": [], # Could extract tags using regex if needed
                            "threatLevel": threat_level,
                            "lastModified": datetime.fromtimestamp(os.path.getmtime(filepath)).isoformat()
                        })
                    except Exception as e:
                        print(f"  [!] Error reading {file}: {e}")

    # Add the root "Live_AI_Intelligence_Brief.md" if it exists
    brief_path = os.path.join(VAULT_PATH, "Live_AI_Intelligence_Brief.md")
    if os.path.exists(brief_path):
        try:
            with open(brief_path, 'r', encoding='utf-8') as f:
                content = f.read()
            documents.append({
                "id": "Live_AI_Intelligence_Brief",
                "title": "Live AI Intelligence Brief",
                "filename": "Live_AI_Intelligence_Brief.md",
                "relativePath": "Live_AI_Intelligence_Brief.md",
                "category": "_root",
                "content": content,
                "preview": content[:500].strip(),
                "tags": ["PRIMARY", "BRIEF"],
                "threatLevel": "high",
                "lastModified": datetime.fromtimestamp(os.path.getmtime(brief_path)).isoformat()
            })
        except Exception as e:
            print(f" [!] Error reading Brief: {e}")

    if not documents:
        print("[!] No documents found to sync.")
        return

    print(f"[+] Syncing {len(documents)} documents to Sovereign Dashboard...")
    
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json"
    }
    
    try:
        # Push in batches if too large, but 50-100 docs is usually fine in one go
        response = requests.post(DASHBOARD_URL, json={"documents": documents}, headers=headers, timeout=30)
        if response.status_code == 200:
            print(f"[SUCCESS] Vault sync complete: {response.json().get('count')} documents updated in cloud DB.")
        else:
            print(f"[ERROR] Sync failed: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"[ERROR] Failed to connect to dashboard API: {e}")

if __name__ == "__main__":
    sync_vault()
