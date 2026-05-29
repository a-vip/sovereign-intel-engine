# 1. Enforce pristine UTF-8 encoding
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$baseFolder = "C:\AI_Workspace\Obsidian\Avi"
$intelFolder = "$baseFolder\Automated_Intel_Dossiers"
$hubFile = "$baseFolder\🌐_Global_Command_Hub.md"

if (-not (Test-Path $intelFolder)) { New-Item -ItemType Directory -Path $intelFolder | Out-Null }

# 2. 🎯 THE TARGET LIST (You can change these names anytime you run it)
$targetList = @(
    "DoD Directive 3000.09 (US Autonomous Weapons Policy)",
    "Elbit Systems (AI and Drone Manufacturing)",
    "BAE Systems (AI Logistics and Targeting)"
)

Write-Host "Initiating Autonomous OSINT Crawler..." -ForegroundColor Cyan

foreach ($target in $targetList) {
    $safeName = $target -replace ' \(.*?\)', '' -replace ' ', '_' -replace '\.', '_'
    $targetFile = "$intelFolder\$safeName.md"
    $timestamp = Get-Date -Format "yyyy-MM-dd"

    if (-not (Test-Path $targetFile)) {
        Write-Host "Executing Deep OSINT for: $target..." -ForegroundColor Yellow

        # 3. The Adaptive Prompt
        $crawlerPrompt = @"
CRITICAL INSTRUCTION: You are an OSINT legal researcher for a disarmament campaign. Execute a deep search for: '$target'.

If it is a MILITARY POLICY/LAW, format it like this:
### ⚖️ Legal Summary
[Detail what the policy dictates]
### 🚨 IHL & Disarmament Friction
[Detail loopholes, human rights concerns, and why campaigners oppose it]

If it is a DEFENSE CONTRACTOR/COMPANY, format it like this:
### ⚙️ Primary AI & Weapons Systems
[List 2-3 specific AI or drone systems they build]
### 📢 Corporate Complicity & IHL Risks
[Detail their involvement in controversial conflicts or mass surveillance]

Output strictly in Markdown. No conversational filler.
"@

        # 4. Fetch Data
        $researchData = npx.cmd --yes @google/gemini-cli -p $crawlerPrompt

        # 5. Build and Save File
        $yaml = @"
---
date_crawled: "$timestamp"
automation: "OSINT Crawler"
tags: [Automated Intel, OSINT]
---
# 👁️ $target

"@
        $finalContent = $yaml + $researchData
        $finalContent | Out-File -FilePath $targetFile -Encoding utf8
        Write-Host "✔️ Saved $safeName.md" -ForegroundColor Green

        # 6. AUTO-LINK TO THE GLOBAL HUB
        $hubLink = "- [[$safeName]]"
        Add-Content -Path $hubFile -Value $hubLink -Encoding utf8
        Write-Host "🔗 Injected [[$safeName]] into Global Command Hub!" -ForegroundColor DarkCyan

        # 7. Rate Limit Protection
        Write-Host "⏳ Pausing for 60 seconds to clear API rate limits..." -ForegroundColor Gray
        Start-Sleep -Seconds 60
    } else {
        Write-Host "⏩ $safeName already exists. Skipping." -ForegroundColor DarkGray
    }
}

Write-Host "✅ Crawler sweep complete! Check your Graph View." -ForegroundColor Green