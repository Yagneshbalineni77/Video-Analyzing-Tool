"""Copies videos from a phone over the Wi-Fi. Started with GET FROM PHONE.bat.

The phone shares its files with the FTP function of its own file manager (on a Xiaomi: File Manager, menu, FTP) and shows an address such as
ftp://192.168.1.20:2121. The laptop connects to the phone, never the other way round, so nothing has to be opened on the laptop.
Only the folders that a person picks are copied, only videos, and nothing on the phone is changed. The smallest videos come first.
After a break, a video goes on where it stopped if the phone can do that. Some phones cannot: there the video starts again from its beginning.
Address and folder numbers can also be given at the start: from_phone.py ftp://192.168.1.20:2121 1 3
"""
import ctypes
import ftplib
import getpass
import ipaddress
import os
import re
import shutil
import socket
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
KINDS = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".3gp", ".webm")
LEAVE, TRIES, STARTS, SPARE = ("/android/data", "/android/obb", "/miui"), 12, 3, 5 * 1024 ** 3
WAIT, WAIT_LONG = 25, 240                                                        # seconds of silence before a copy is given up; long if the video would start from zero
LINE = re.compile(r"^([-dl])\S*\s+\d+\s+\S+\s+(?:\S+\s+)?(\d+)\s+\w{3}\s+\d+\s+[\d:]+\s(.+)$")
BROKEN = (ftplib.error_temp, ftplib.error_proto, EOFError, OSError)


def address(text):
    """"ftp://192.168.1.20:2121/" -> ("192.168.1.20", 2121). Only addresses inside the own network."""
    m = re.search(r"(\d+\.\d+\.\d+\.\d+)(?::(\d+))?", text)
    if not m or not ipaddress.ip_address(m[1]).is_private:
        raise ValueError("That is not an address of a phone on this Wi-Fi. It looks like ftp://192.168.1.20:2121")
    return m[1], int(m[2] or 2121)


class Phone:
    def __init__(self, host, port):
        self.at, self.who, self.ftp, self.goes_on = (host, port), ("anonymous", "phone"), None, True

    def open(self):
        self.close()
        f = ftplib.FTP(timeout=25, encoding="utf-8")
        f.connect(*self.at)
        try:
            f.login(*self.who)
        except ftplib.error_perm:
            if self.who[0] != "anonymous":
                raise
            print("The phone asks for a name and a password. They are shown on the phone, in the FTP settings.")
            self.who = input("Name: ").strip(), getpass.getpass("Password (stays hidden): ")
            f.login(*self.who)
        f.voidcmd("TYPE I")
        try:
            f.sendcmd("REST 0")                                                  # can this phone send the rest of a file?
            self.goes_on = True
        except ftplib.error_perm:
            self.goes_on = False
        self.ftp = f

    def close(self):
        if self.ftp:
            try:
                self.ftp.close()
            except OSError:
                pass
            self.ftp = None

    def folder(self, path):
        """(folders, [(video, bytes)]) of one folder"""
        lines, dirs, files = [], [], []
        self.ftp.cwd(path)
        self.ftp.retrlines("LIST", lines.append)
        for m in filter(None, map(LINE.match, lines)):
            kind, size, name = m[1], int(m[2]), m[3]
            if kind == "d" and not name.startswith(".") and not (path.rstrip("/") + "/" + name).lower().endswith(LEAVE):
                dirs.append(name)
            elif kind == "-" and name.lower().endswith(KINDS) and size:
                files.append((name, size))
        return dirs, files

    def videos(self, deepest=7):                                                 # WhatsApp: /Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Video
        """{folder: [(video, bytes)]}"""
        found, todo = {}, [("/", 0)]
        while todo:
            path, deep = todo.pop(0)
            try:
                dirs, files = self.folder(path)
            except ftplib.error_perm:                                        # a folder that the phone keeps to itself
                continue
            if files:
                found[path] = sorted(files)
            if deep < deepest:
                todo += [(path.rstrip("/") + "/" + d, deep + 1) for d in dirs]
        return found

    def copy(self, path, size, target, show):
        """One video. Goes on where it stopped, also after a new start of the program, or starts again if the phone cannot do that."""
        part, tries, starts = target + ".part", 0, 0
        while True:
            have = os.path.getsize(part) if os.path.exists(part) else 0
            if have == size:
                os.replace(part, target)
                if os.path.exists(target + ".broken"):
                    os.remove(target + ".broken")
                return
            try:
                if not self.ftp:
                    self.open()
                if have > size or have and not self.goes_on:
                    longest = os.path.getsize(target + ".broken") if os.path.exists(target + ".broken") else 0
                    if longest < have < size:                                    # the longest piece is kept, until the whole video is here
                        os.replace(part, target + ".broken")
                    else:
                        os.remove(part)
                    have, starts = 0, starts + 1
                    if starts > STARTS:
                        raise Later("the Wi-Fi broke off too often")
                self.ftp.voidcmd("TYPE I")                                       # reading a folder switches to text, and text mode changes the bytes of a video
                with open(part, "ab") as f:
                    s = self.ftp.transfercmd("RETR " + path, have or None)
                    s.settimeout(WAIT if self.goes_on else WAIT_LONG)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    with s:
                        while b := s.recv(1 << 18):
                            f.write(b)
                            have += len(b)
                            tries = 0
                            show(have)
                self.ftp.voidresp()
                if have > size:
                    os.remove(part)
                    raise ftplib.error_reply("the phone sent more than the video holds, so this copy is not right")
            except BROKEN as e:
                self.close()
                tries += 1
                if tries > TRIES:
                    raise OSError(f"The phone does not answer any more ({e}).") from e
                print("\n   The Wi-Fi broke off. Trying again in 5 seconds. Keep the phone's screen on.", flush=True)
                time.sleep(float(os.environ.get("PHONE_WAIT", 5)))


class Later(Exception):
    """This video did not work now, the next one may."""


def safe(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:140] or "video"


def main():
    print("On the phone: File Manager, menu, FTP, Start. Then type the address that the phone shows.\n")
    given = sys.argv[1:]
    while True:
        try:
            phone = Phone(*address(given.pop(0) if given else input("Address: ")))
            print("Looking for the phone ...", flush=True)
            phone.open()
            break
        except ValueError as e:
            print(e, "\n")
        except (OSError, ftplib.Error, EOFError) as e:
            if isinstance(e, EOFError) and not sys.stdin.isatty():
                sys.exit("No address was given.")
            print(f"The phone was not reached ({e}).\n- Is FTP still running on the phone, with the screen on?\n- Are both on the same Wi-Fi? Some office networks keep devices apart: then use a USB cable.\n")
    print("Looking for videos. This can take a minute ...", flush=True)
    found = phone.videos()
    if not found:
        sys.exit("No videos were found on the phone.")
    names, gb = list(found), lambda files: sum(s for _, s in files) / 1024 ** 3
    print("\nVideos on the phone:")
    for i, n in enumerate(names, 1):
        print(f"  {i:2}.  {n}   {len(found[n])} videos, {gb(found[n]):.1f} GB")
    while True:
        picked = [int(x) for x in re.findall(r"\d+", " ".join(given) or input("\nWhich folders? Type the numbers, for example 1 3: "))]
        given = []
        if picked and all(1 <= x <= len(names) for x in picked):
            break
        print("Please type numbers from the list.")
    base, todo = os.environ.get("PHONE_TO") or os.path.join(ROOT, "new videos"), []
    for x in dict.fromkeys(picked):
        n = names[x - 1]
        d = os.path.join(base, safe(n.strip("/").split("/")[-1] or "phone"))
        todo += [(n.rstrip("/") + "/" + f, s, os.path.join(d, safe(f))) for f, s in found[n]]
    new = sorted((t for t in todo if not (os.path.exists(t[2]) and os.path.getsize(t[2]) == t[1])), key=lambda t: t[1])
    need = sum(s for _, s, _ in new)
    os.makedirs(base, exist_ok=True)
    if shutil.disk_usage(base).free < need + SPARE:
        sys.exit(f"Not enough free space: {need / 1024 ** 3:.1f} GB are needed. Pick fewer folders.")
    print(f"\n{len(new)} videos to copy, {need / 1024 ** 3:.1f} GB. {len(todo) - len(new)} are already here. Keep the phone's screen on.\n")
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)               # the laptop stays awake until this program ends
    start, before, bad, again = time.time(), 0, [], set()
    for i, (path, size, target) in enumerate(new, 1):                            # a video that did not work is put at the end once
        if os.path.exists(target):                                             # another video with the same name: keep both
            a, b = os.path.splitext(target)
            target = next(p for k in range(2, 9999) if not os.path.exists(p := f"{a} ({k}){b}") or os.path.getsize(p) == size)
            if os.path.exists(target):
                continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        first, last = os.path.getsize(target + ".part") if phone.goes_on and os.path.exists(target + ".part") else 0, [0.0]

        def show(have):
            now = time.time()
            if now - last[0] > 1 or have == size:
                last[0] = now
                speed = max((before + have - first) / max(now - start, .5), 1)
                print(f"\r{i}/{len(new)}  {os.path.basename(target)[:42]:42} {have / size:4.0%}   {speed / 1e6:5.1f} MB/s, about {(need - before - have) / speed / 60:.0f} min left   ", end="", flush=True)
        try:
            phone.copy(path, size, target, show)
            before += size - first
            need -= first
            print()
        except (OSError, ftplib.Error, Later) as e:
            if isinstance(e, Later) and path not in again:
                again.add(path)
                new.append((path, size, target))
                print("\n   This one comes again at the end.")
                continue
            bad.append(os.path.basename(target))
            print(f"\n   Not copied: {e}")
            if isinstance(e, OSError) and not isinstance(e, socket.timeout) and "answer" in str(e):
                break
    phone.close()
    print(f"\nDone. The videos are in {base}")
    if bad:
        print(f"{len(bad)} not finished. Start this again with the same folder: finished videos are not copied twice.")
    print("Next: drag that folder onto CHECK VIDEOS.bat to see which ones are good. Stop FTP on the phone now.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Start again with the same folder to go on.")
