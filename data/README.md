# Your videos and labels

This folder is empty in the repository. For training, fill it like this:

```
data\videos\Cladding\my video.mp4
data\sheets\Cladding\my video.xlsx
```

- The sheet has the **same name** as its video.
- The folder is the kind of work. `Carpentry`, `Binding` and `Packing` are known names. Every other folder counts as cladding.
- If one job was filmed in two parts, name them `my video (1st half)` and `my video (2nd half)`. They then count as one job in the tests.

Each Excel file needs a sheet called `Timeline`. The first row holds the headings, then one row per step:

| Column | Contents | Example |
|---|---|---|
| A | number | 1 |
| B | start, mm:ss | 00:00 |
| C | end, mm:ss | 00:12 |
| D | start in seconds | 0 |
| E | end in seconds | 12 |
| F | length in seconds | 12 |
| G | category: VA, ENVA or NVA | VA |
| H | activity | Stapling fabric along edge |

The steps must follow each other without gaps. The results in the main README come from 20 videos, 132 minutes.
