# Group Photo Namer

A free, open source **face recognition app for Windows that names everyone in a group
photo**. It finds every face, matches people against your own headshots, works out the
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

## What you need

- Windows 10 or 11 (64-bit)
- **Python 3.13 (64-bit).** The app was tested with
  [Python 3.13.17](https://www.python.org/downloads/release/python-31317/).
  Python is not included here.
- Internet for the first start only, to get the add-ons in `requirements.txt`

## Install

1. Install [Python 3.13](https://www.python.org/downloads/release/python-31317/).
   Choose **Windows installer (64-bit)**.
2. [Download Group Photo Namer](https://github.com/nwnielsen2006/group-photo-namer/archive/refs/tags/v1.0.zip).
3. Right-click the downloaded file and choose **Extract All**.
4. Double-click **Group Photo Namer**. The first time, it gets its add-ons, which
   takes a few minutes. After that it opens right away.

**If Windows blocks the files:** they are not signed by a registered publisher, so
Windows may warn about them or block them after a download. Smart App Control, on
some Windows 11 computers, may not allow them at all.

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
| `Group Photo Namer.bat` | Opens the app |
| `requirements.txt` | The add-ons the app gets the first time it opens |
| `app files/App/app.py` | The windows and buttons |
| `app files/App/core.py` | Finding faces, matching, rows and the finished page |
| `app files/App/importer.py` | Reading headshots from PDFs and pictures |
| `app files/App/projects.py` | Saved projects |
| `app files/App/ui.py` | The look of the app |
| `app files/App/models/` | The face finding and matching models |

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
