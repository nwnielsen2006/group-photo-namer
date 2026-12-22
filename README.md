# Group Photo Namer

A free, open source **face recognition app for Windows, Mac and Linux that names everyone
in a group photo**. It finds every face, matches people against your own headshots, works out the
rows, and makes a labeled page ready to print with the names listed front to back,
left to right.

Everything runs on your own computer. There is no account and no monthly cost,
and your photos are never uploaded.

**[Visit the website](https://nwnielsen2006.github.io/group-photo-namer/)**

![The home screen](docs/home.png)

## What it does

- **Finds faces** in large group photos. You can add any it misses with a double-click.
- **Recognizes people** from a headshot catalog that all your projects share.
- **Reads headshots** from PDFs or pictures, with the names beside or below each face.
- **Understands last name first**, so "Doe, John" becomes John Doe, and can add titles
  one person at a time, such as Elder Doe or Doctor Doe.
- **Works out the rows**, and lets you move a person or redraw a whole row.
- **Checks with you**, showing each face beside that person's headshot before a page is saved.
- **Learns as it goes.** Faces you confirm help it recognize people as they change.
- **Saves your projects** as you work, so you can reopen and change them later.

Finished pages are saved as a PDF, a picture and a list of names.

## Good for

- Labeling class photos, team photos and yearbook pages
- Tagging faces in church, club, staff and family reunion photos
- Making a photo caption or name list for any large group picture

It is written in Python, with OpenCV for face detection (YuNet) and facial recognition
(SFace).

## Download

Each download is complete. Pick your computer, and there is one file to open.

- **[Windows](https://github.com/nwnielsen2006/group-photo-namer/releases/latest/download/Group-Photo-Namer-Windows.zip)**
- **[Mac](https://github.com/nwnielsen2006/group-photo-namer/releases/latest/download/Group-Photo-Namer-Mac.zip)**
- **[Linux](https://github.com/nwnielsen2006/group-photo-namer/releases/latest/download/Group-Photo-Namer-Linux.zip)**

## What you need

- Windows 10 or 11 (64-bit), macOS 14 or newer, or a 64-bit Linux desktop
- **Python 3.13 (64-bit).** Python is not included. On Linux, 3.12 and 3.14 also work.
- Internet for the first start only, to get the add-ons in `requirements.txt`

## Install

**Windows**

1. Install [Python 3.13](https://www.python.org/downloads/release/python-31317/). Choose **Windows installer (64-bit)**.
2. Download the Windows version, right-click it and choose **Extract All**.
3. Double-click **Group Photo Namer**.

**Mac**

1. Install [Python 3.13](https://www.python.org/downloads/release/python-31317/). Choose **macOS 64-bit universal2 installer**.
2. Download the Mac version and double-click it to unzip it.
3. Double-click **Group Photo Namer**. If your Mac blocks it and you trust it, open
   **System Settings**, then **Privacy & Security**, and click **Open Anyway**.

**Linux**

1. Install Python with its window and add-on tools. On Ubuntu, Mint or Debian:
   `sudo apt install python3 python3-tk python3-pip`
2. Download the Linux version and unzip it.
3. Right-click **Group Photo Namer.sh** and choose **Run as a Program**.

The first start takes a few minutes. After that it opens right away.

**If your computer warns about the files or blocks them:** they are not signed by a
registered publisher. Smart App Control, on some Windows 11 computers, may not allow
them at all.

The Mac and Linux versions are new. If something looks wrong, please
[report it](https://github.com/nwnielsen2006/group-photo-namer/issues).

## How to use it

1. **Add headshots** to your catalog. You add each person only once. If you have no
   headshots, skip this and name people as you go.
2. **Choose a group photo.** For anyone it doesn't know, the app asks "Who is this?"
3. **Check the names and rows**, fill in the title, and save the page.

Click **How it works** in the app for more help.

## Where your photos are kept

Headshots, projects and finished pages are in your **Documents** folder, in
**Group Photo Namer**. They are kept apart from the app, so sharing the app does not
share your photos. To make a backup, copy that folder.

Face recognition makes mistakes, so check the names before you share a page. Please
get people's permission before you add their faces.

## What's in this folder

| File | What it is |
| --- | --- |
| `Group Photo Namer.bat` | Opens the app on Windows |
| `starters/` | Opens the app on Mac and Linux, and a short guide for each system |
| `requirements.txt` | The add-ons the app gets the first time it opens |
| `app files/App/app.py` | The windows and buttons |
| `app files/App/core.py` | Finding faces, matching, rows and the finished page |
| `app files/App/importer.py` | Reading headshots from PDFs and pictures |
| `app files/App/projects.py` | Saved projects |
| `app files/App/ui.py` | The look of the app |
| `app files/App/models/` | The face finding and matching models |
| `tools/` | Makes the three downloads, and checks that the app works |
| `docs/` | The website |

The face matching model is stored in pieces to fit GitHub's upload limits. The app
joins them by itself.

## License

Free for anyone to use, change, share or sell, under the
[MIT License with one added rule](LICENSE): **you must give credit and link to the
original, no matter how much you change it.**

If you share this app or anything made from it, include this where people can
easily find it:

> Based on [Group Photo Namer](https://github.com/nwnielsen2006/group-photo-namer) by nwnielsen2006

The two face models have their own licenses, listed below.

## Credits

- Face finding: [YuNet](https://github.com/opencv/opencv_zoo), MIT License
- Face matching: [SFace](https://github.com/opencv/opencv_zoo), Apache License 2.0
- Built with Python, OpenCV, NumPy, Pillow and pypdfium2

The model licenses are in `app files/App/models/`.
