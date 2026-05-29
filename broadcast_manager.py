import os
import shutil
import subprocess
import sys
from mastodon import Mastodon

# Configuration
MASTODON_SERVER = 'https://mastodon.social'
MASTODON_TOKEN = os.getenv('MASTODON_API_TOKEN', 'C1rXydWR6iLfHoqqVoUlFwDE14dFKupVdYEMKO4f6os')
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
BASE_DIR = os.path.join(SCRIPT_DIR, 'Advocacy_Outbound') if os.path.exists(os.path.join(SCRIPT_DIR, 'Advocacy_Outbound')) else os.path.join(PARENT_DIR, 'Advocacy_Outbound')
QUEUE_DIR = os.path.join(BASE_DIR, 'Broadcast_Queue')
ARCHIVE_DIR = os.path.join(BASE_DIR, 'Broadcast_Archive')

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def main():
    # Initialize Mastodon
    try:
        mastodon = Mastodon(
            access_token=MASTODON_TOKEN,
            api_base_url=MASTODON_SERVER
        )
    except Exception as e:
        print(f"CRITICAL ERROR: Could not initialize Mastodon API. Check your token/connection.\n{e}")
        sys.exit(1)

    while True:
        clear_screen()
        print("==================================================")
        print("       HUMAN-IN-THE-LOOP BROADCAST MANAGER        ")
        print("==================================================")
        
        # Scan for .md files
        try:
            files = [f for f in os.listdir(QUEUE_DIR) if f.endswith('.md')]
        except FileNotFoundError:
            print(f"ERROR: Queue directory not found at {QUEUE_DIR}")
            break
        
        if not files:
            print("\n[!] No pending posts in Broadcast_Queue.")
            input("\nPress Enter to refresh or Q to quit...")
            continue

        print(f"\nPending Posts ({len(files)}):")
        for i, filename in enumerate(files):
            print(f"  [{i+1}] {filename}")
        print("\n  [Q] Quit")

        choice = input("\nSelect a post index to verify/edit: ").strip().lower()
        if choice == 'q':
            break

        try:
            idx = int(choice) - 1
            if 0 <= idx < len(files):
                selected_file = files[idx]
                file_path = os.path.join(QUEUE_DIR, selected_file)
                
                # Open in default editor
                print(f"\n[+] Opening '{selected_file}' in default editor...")
                # 'start' is a shell command, so we use shell=True
                subprocess.run(f'start "" "{file_path}"', shell=True)
                
                print("\nVerification Mode Active:")
                print("1. Edit the file in your text editor.")
                print("2. Save and close the editor.")
                input("3. Press Enter HERE to proceed to confirmation...")

                # Final confirmation
                confirm = input(f"\n[?] Schedule/Post '{selected_file}' to Mastodon? [Y/N]: ").strip().upper()
                if confirm == 'Y':
                    try:
                        print(f"\n[+] Reading content (UTF-8)...")
                        with open(file_path, 'r', encoding='utf-8') as f:
                            content = f.read()

                        if not content.strip():
                            print("WARNING: File is empty. Skipping post.")
                            input("\nPress Enter to continue...")
                            continue

                        print(f"[+] Publishing to {MASTODON_SERVER}...")
                        mastodon.status_post(content)
                        print("\n[SUCCESS] Status posted successfully!")

                        # Move to archive
                        if not os.path.exists(ARCHIVE_DIR):
                            os.makedirs(ARCHIVE_DIR)
                        
                        dest_path = os.path.join(ARCHIVE_DIR, selected_file)
                        # Handle collision in archive if file exists
                        if os.path.exists(dest_path):
                            base, ext = os.path.splitext(selected_file)
                            import time
                            dest_path = os.path.join(ARCHIVE_DIR, f"{base}_{int(time.time())}{ext}")

                        shutil.move(file_path, dest_path)
                        print(f"[+] Archived to: {os.path.basename(dest_path)}")
                        input("\nPress Enter to continue...")
                    except Exception as e:
                        print(f"\n[ERROR] Failed to post: {e}")
                        print("[!] The file remains in the Queue for retry.")
                        input("\nPress Enter to continue...")
                else:
                    print("\n[-] Post cancelled. File remains in queue.")
                    input("\nPress Enter to continue...")
            else:
                print("\n[!] Invalid selection.")
                input("\nPress Enter to continue...")
        except ValueError:
            print("\n[!] Please enter a valid number or 'Q'.")
            input("\nPress Enter to continue...")

if __name__ == "__main__":
    main()
