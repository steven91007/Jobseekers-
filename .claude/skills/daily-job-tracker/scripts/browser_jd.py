#!/usr/bin/env python3
"""Fallback JD reader: when a plain fetch fails, read the posting from the candidate's own Windows Chrome.

Opens the URL as a new tab in Chrome, reads that page's text through Windows UI Automation (works while the PC is
locked, where a screenshot would only show the lock screen), then closes the tab it added. It sends no keystrokes,
takes no screenshots and reads no other tab. One page at a time: a fallback for single postings, not a crawler.
On macOS the same is done with a Safari window of its own (AppleScript; allow "control Safari" once).

LinkedIn is refused (rule in score_jobs.fetch_jd: do not work around its block; this Chrome is logged in to the
candidate's account). Any failure returns None, so callers fall through to their next option.

Usage: browser_jd.py <url>   prints the JD text and the cache path; exit 1 when it could not be read.
Env: PIPELINE_DATA (cache dir parent), BROWSER_JD_TIMEOUT (s, default 90).
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
MIN_CHARS = 400  # same floor as score_jobs.fetch_jd
LIMIT = 60_000
CACHE_HOURS = 24
BAD_TITLE = re.compile(r"錯誤頁|access denied|just a moment|attention required|page not found|\b404\b|\b403\b|"
                       r"sign in|log ?in\b|登入", re.I)

# __URL_B64__ is base64 of the URL, so the URL can never break out into the script.
# Why a tab and not a new window: a window opened with --new-window exposed no page content to UI Automation (tested
# 2026-11-07). Each tab of a window has its own Document, so only the Document named like the active tab is read:
# reading the whole window mixes in the other tabs and returns the WRONG job.
PS_TEMPLATE = r"""
$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$A=[Windows.Automation.AutomationElement]; $CT=[Windows.Automation.ControlType]; $TS=[Windows.Automation.TreeScope]
function ByType($t){ New-Object Windows.Automation.PropertyCondition($A::ControlTypeProperty,$t) }
$wc=New-Object Windows.Automation.PropertyCondition($A::ClassNameProperty,'Chrome_WidgetWin_1')
function ChromeWindows { @($A::RootElement.FindAll($TS::Children,$wc) | Where-Object { $_.Current.Name -like '* - Google Chrome' }) }
function Address($w){ try { $e=$w.FindFirst($TS::Descendants,(ByType $CT::Edit)); if($e){ return [string]$e.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value } } catch {}; '' }
# Windows drops '&' from a window title ('analytics & AI' → 'analytics  AI', 104 job 96lac 2026-11-24), so names
# are compared without '&'.
function Same($a,$b){ ($a -replace '&','') -eq ($b -replace '&','') }
function TabsNamed($w,$name){ @($w.FindAll($TS::Descendants,(ByType $CT::TabItem)) | Where-Object { (Same $_.Current.Name $name) -or ($_.Current.Name -replace '&','').StartsWith(($name -replace '&','') + ' - ') }) }
function PageText($d){
  try { return [string]$d.GetCurrentPattern([Windows.Automation.TextPattern]::Pattern).DocumentRange.GetText(60000) } catch {}
  (@($d.FindAll($TS::Descendants,(ByType $CT::Text)) | ForEach-Object { $_.Current.Name }) -join "`n")
}
$url=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__URL_B64__'))
$hostname=([Uri]$url).Host.ToLower() -replace '^www\.',''
$before=@{}; foreach($w in ChromeWindows){ $before[$w.Current.NativeWindowHandle]=$w.Current.Name }
$alltabs=@(); foreach($w in ChromeWindows){ $alltabs+=@($w.FindAll($TS::Descendants,(ByType $CT::TabItem)) | ForEach-Object { $_.Current.Name -replace ' - [^-]*\d+(\.\d+)? [MG]B$','' }) }
Start-Process chrome -ArgumentList ('"' + $url + '"')
$win=$null; $doc=$null; $title=''; $text=''; $prev=-1; $stable=0
for($i=0;$i -lt 20 -and $stable -lt 2;$i++){
  Start-Sleep -Seconds 2
  if(-not $win){
    foreach($w in ChromeWindows){
      $n=$w.Current.NativeWindowHandle
      if(((-not $before.ContainsKey($n)) -or $before[$n] -ne $w.Current.Name -or (Address $w) -like "*$hostname*") -and (Address $w) -like "*$hostname*"){ $win=$w; break }
    }
    if(-not $win){ continue }
  }
  $title=$win.Current.Name -replace ' - Google Chrome$',''
  $doc=@($win.FindAll($TS::Descendants,(ByType $CT::Document)) | Where-Object { Same $_.Current.Name $title }) | Select-Object -Last 1
  if(-not $doc){ continue }
  $text=PageText $doc
  if($text.Length -gt 0 -and $text.Length -eq $prev){ $stable++ } else { $stable=0 }
  $prev=$text.Length
}
if(-not $win){ Write-Output '{"error":"the page did not open in a Chrome window"}'; exit 0 }
$final=Address $win
$had=@($alltabs | Where-Object { Same $_ $title }).Count
$tabs=TabsNamed $win $title
$closed=$false
if($tabs.Count -gt $had -and $title){  # only the tab this run added: the same title was open fewer times before
  $btn=$tabs[-1].FindFirst($TS::Children,(ByType $CT::Button))
  if($btn){ $btn.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke(); $closed=$true }
}
$o=@{title=$title; final_url=$final; text=$text; closed=$closed}
if(-not $doc){ $o.error='Chrome did not expose the page content for this window' }
$o | ConvertTo-Json -Compress
"""


def data_dir():
    default = Path(__file__).resolve().parents[4] / "data" / "pipeline"
    return Path(os.environ.get("PIPELINE_DATA") or default) / "browser_jd"


def cache_path(url):
    key = re.sub(r"[?#].*$", "", (url or "").strip().lower())
    return data_dir() / (hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] + ".txt")


def allowed(url):
    return bool(re.match(r"https?://\S+$", url or "", re.I)) and not re.search(r"linkedin\.com", url, re.I)


def run_powershell(url, timeout):
    script = PS_TEMPLATE.replace("__URL_B64__", base64.b64encode(url.encode("utf-8")).decode("ascii"))
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    p = subprocess.run([POWERSHELL, "-NoProfile", "-STA", "-EncodedCommand", enc], capture_output=True, timeout=timeout)
    return p.stdout.decode("utf-8", "replace")


SAFARI = """
on run argv
  set sep to character id 31
  tell application "Safari"
    set d to make new document with properties {URL:(item 1 of argv)}
    set w to id of window 1
    set body to ""
    set prev to -1
    set stable to 0
    repeat 20 times
      delay 2
      try
        set body to text of document of window id w
      end try
      if (length of body) > 0 and (length of body) = prev then
        set stable to stable + 1
      else
        set stable to 0
      end if
      set prev to length of body
      if stable >= 2 then exit repeat
    end repeat
    try
      set t to name of document of window id w
      set u to URL of document of window id w
    on error msg number n
      close window id w
      error msg number n
    end try
    close window id w
  end tell
  return t & sep & u & sep & body
end run
"""


def run_safari(url, timeout):
    """macOS: the same page text through AppleScript, from a Safari window this run opens and closes."""
    p = subprocess.run(["osascript", "-e", SAFARI, url], capture_output=True, timeout=timeout)
    if p.returncode:
        return json.dumps({"error": "Safari: " + p.stderr.decode("utf-8", "replace").strip()[:300]})
    title, final, text = (p.stdout.decode("utf-8", "replace").split("\x1f", 2) + ["", ""])[:3]
    return json.dumps({"title": title, "final_url": final, "text": text, "closed": True}, ensure_ascii=False)


def host_of(url):
    u = re.sub(r"^https?://", "", (url or "").strip().lower())
    return re.sub(r"^www\.", "", re.split(r"[/?#]", u, 1)[0])


def same_site(wanted, final):
    """True when the address bar is still on the requested site (guards against reading some other tab)."""
    a, b = host_of(wanted), host_of(final)
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def parse_output(out, url=""):
    """(page text, None) or (None, reason). The JSON is the last line starting with '{'."""
    line = next((ln for ln in reversed(out.splitlines()) if ln.startswith("{")), None)
    if not line:
        return None, "no output from PowerShell"
    try:
        d = json.loads(line)
    except ValueError:
        return None, "unreadable output from PowerShell"
    if d.get("error"):
        return None, d["error"]
    title, final = str(d.get("title") or ""), str(d.get("final_url") or "")
    if url and not same_site(url, final):
        return None, f"address bar is on another site: {final}"
    if BAD_TITLE.search(title):
        return None, f"error or login page: {title}"
    text = re.sub(r"\n\s*\n+", "\n", str(d.get("text") or "").replace("￼", "").replace("\r", "")).strip()
    if len(text) < MIN_CHARS:
        return None, f"page text too short ({len(text)} chars): {title}"
    return f"{title}\n\n{text}"[:LIMIT], None


def read(url, log=print, runner=None):
    """JD text from Chrome, or None. A result is cached for CACHE_HOURS so a re-run does not reopen the page."""
    if not allowed(url):
        log(f"browser_jd: refused {url}")
        return None
    path = cache_path(url)
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_HOURS * 3600:
        return path.read_text(encoding="utf-8")
    if runner is None:
        runner = run_safari if sys.platform == "darwin" else run_powershell
        if runner is run_powershell and not os.path.exists(POWERSHELL):
            log("browser_jd: Windows PowerShell not available")
            return None
    try:
        out = runner(url, int(os.environ.get("BROWSER_JD_TIMEOUT") or 90))
    except (OSError, subprocess.SubprocessError) as e:
        log(f"browser_jd: failed {url}: {e}")
        return None
    text, why = parse_output(out, url)
    if not text:
        log(f"browser_jd: could not read {url}: {why}")
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    log(f"browser_jd: read {len(text)} chars from the browser: {url}")
    return text


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    text = read(argv[0], log=lambda m: print(m, file=sys.stderr))
    if not text:
        return 1
    print(text)
    print(f"\n[cache: {cache_path(argv[0])}]")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
