import psutil

print("Scanning for orphaned Brave Puppeteer processes...")
count = 0
for p in psutil.process_iter():
    try:
        name = p.name().lower()
        if 'brave' in name:
            cmd = p.cmdline()
            # If it's a Puppeteer process, it will have 'session_data' or 'user-data-dir' in the arguments
            if any('session_data' in arg or 'user-data-dir' in arg for arg in cmd):
                print(f"Killing orphaned process: PID {p.pid} - {' '.join(cmd[:3])}...")
                p.kill()
                count += 1
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        pass

print(f"Cleanup done. Terminated {count} processes.")
