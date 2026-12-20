-- Native first-start chooser; no Python or Qt is needed to open this window.
on run argv
 set packageDir to item 1 of argv
 try
  if (count of argv) > 1 then
   set logPath to item 3 of argv
   set resultButton to button returned of (display dialog "The graphical application could not start. No packages were installed. Open the log or choose an environment." with title "PyQuakeLoc" buttons {"Close", "View log", "Environment"} default button "View log")
   if resultButton is "Close" then return
   if resultButton is "View log" then
    do shell script "/usr/bin/open -t " & quoted form of logPath
    return
   end if
  end if
  set picked to choose from list {"Use an existing Python environment", "Create a complete environment", "Repair an existing environment"} with title "PyQuakeLoc 1.0" with prompt "Choose how to prepare PyQuakeLoc. Using an existing environment verifies it without installing packages." default items {"Use an existing Python environment"} OK button name "Continue" cancel button name "Cancel"
  if picked is false then return
  set choice to item 1 of picked
  if choice is "Create a complete environment" then
   set parentDir to POSIX path of (choose folder with prompt "Choose where the new Python environment will be created")
   set envName to text returned of (display dialog "New environment folder name:" default answer "PyQuakeLoc-env" with title "PyQuakeLoc" buttons {"Cancel", "Continue"} default button "Continue")
   if envName is "" or envName is "." or envName is ".." or envName contains "/" or envName contains ":" then error "Enter a folder name without / or :."
   set targetPath to parentDir & envName
   set setupMode to "new"
  else
   set envDir to POSIX path of (choose folder with prompt "Choose the existing environment folder containing bin/python (Python 3.12)")
   set targetPath to envDir & "bin/python"
   do shell script "test -x " & quoted form of targetPath
   if choice is "Use an existing Python environment" then
    set setupMode to "verify"
   else
    set setupMode to "repair"
   end if
  end if
  set channelName to "official"
  set indexURL to "https://pypi.org/simple"
  if setupMode is not "verify" then
   set downloadChoice to choose from list {"Official (default)", "Tsinghua mirror", "Custom URLs"} with title "Download sources" with prompt "Downloads are required only for missing or incompatible packages." default items {"Official (default)"}
   if downloadChoice is false then return
   set downloadName to item 1 of downloadChoice
   if downloadName is "Tsinghua mirror" then
    set channelName to "tuna"
    set indexURL to "https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"
   else if downloadName is "Custom URLs" then
    set channelName to text returned of (display dialog "Python conda-forge channel URL:" default answer "https://conda.anaconda.org/conda-forge" with title "Custom Python source")
    set indexURL to text returned of (display dialog "pip package index URL (ending /simple):" default answer "https://pypi.org/simple" with title "Custom package source")
    if channelName does not start with "https://" and channelName does not start with "http://" then error "Enter an HTTP(S) Python channel URL."
    if indexURL does not start with "https://" and indexURL does not start with "http://" then error "Enter an HTTP(S) package index URL."
   end if
  end if
  if setupMode is "verify" then
   set explanation to "Verify and save this interpreter without dependency installation. Terminal will show the verification progress. The graphical application opens after verification succeeds."
  else
   set explanation to "Install Python and dependencies for a new environment, or supplement the selected existing environment. Terminal will show the progress. The graphical application opens only after complete verification succeeds."
  end if
  display dialog explanation & return & return & targetPath with title "PyQuakeLoc" buttons {"Cancel", "Continue"} default button "Continue"
  set shellCommand to "/bin/bash " & quoted form of (packageDir & "/launcher/macos_install_and_open.sh") & " " & quoted form of setupMode & " " & quoted form of targetPath & " " & quoted form of channelName & " " & quoted form of indexURL
  tell application "Terminal"
   activate
   do script shellCommand
  end tell
 on error errorMessage number errorNumber
  if errorNumber is not -128 then display alert "PyQuakeLoc" message errorMessage as warning
 end try
end run
