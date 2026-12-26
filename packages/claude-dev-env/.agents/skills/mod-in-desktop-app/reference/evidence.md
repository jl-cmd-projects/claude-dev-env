# The evidence folder

The evidence folder gets a folder named after the mod. It holds one picture for each release, such as `18.35363.2.png`, plus `<release>-open.png` when `press` is set and `<release>-dark.png` when `dark` is set, and `proof.json` with the tree that Claude Code sent. For each mod it is about to check, a run first deletes `proof.json` and every picture named after a release, your crops from below included. None of those files is older than the last run. Without `--out`, the driver makes a temporary folder and prints its path.

Open every picture. The window is 2800 by 2000 pixels, so shrink it to see the whole, then crop the band above the message box. `1480x360+640+1500` is the crop's width, height, left edge and top edge. For a taller band, raise `360` and lower `1500` by the same amount. Run this in the mod's evidence folder, once for each release:

```bash
release=18.35363.2
convert "$release.png" -resize 512x "$release-whole.png"
convert "$release.png" -crop 1480x360+640+1500 +repage -resize 512x "$release-band.png"
```
