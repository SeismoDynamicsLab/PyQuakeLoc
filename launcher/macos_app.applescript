on run
 try
  set appPath to POSIX path of (path to me)
  set packageDir to do shell script "/usr/bin/dirname " & quoted form of appPath
  set launchPath to packageDir & "/launcher/start_macos.sh"
  do shell script "test -f " & quoted form of launchPath
  set logDir to (POSIX path of (path to library folder from user domain)) & "Logs/PyQuakeLoc"
  do shell script "/bin/mkdir -p " & quoted form of logDir
  set logFile to logDir & "/app-entry.log"
  do shell script "/bin/bash " & quoted form of launchPath & " >> " & quoted form of logFile & " 2>&1 &"
 on error errorMessage
  display alert "PyQuakeLoc could not start" message (errorMessage & return & return & "Keep PyQuakeLoc.app beside launcher, config and pyquakeloc. Startup logs are in ~/Library/Logs/PyQuakeLoc/.") as warning
 end try
end run
