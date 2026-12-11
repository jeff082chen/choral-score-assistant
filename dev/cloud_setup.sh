#!/bin/bash
# Sets up a Linux cloud session (Ubuntu 24.04, x86_64) for the pipeline: the two reading engines and the programs
# the steps call. Meant for the setup script of a Claude Code cloud environment, or to be run once by hand:
#   bash dev/cloud_setup.sh          (from the repository)
# Afterwards:  source ~/csa-tools/env.sh   puts Audiveris on PATH and tells the pipeline where homr is.
# Tried on 2026-12-11: Audiveris 5.11.0, homr 0.7.1 (CPU), Python 3.13.
set -e
TOOLS="${CSA_TOOLS:-$HOME/csa-tools}"
mkdir -p "$TOOLS"

# programs the steps call; skipped quietly where the session may not install packages and they are already there
need=""
for p in tesseract fluidsynth ffmpeg pdftoppm; do command -v $p >/dev/null || need="$need $p"; done
if [ -n "$need" ]; then
  (sudo -n true 2>/dev/null && sudo apt-get update -qq && sudo apt-get install -y -qq tesseract-ocr tesseract-ocr-chi-tra fluidsynth fluid-soundfont-gm ffmpeg poppler-utils) \
    || echo "missing programs:$need (install tesseract-ocr, fluidsynth, fluid-soundfont-gm, ffmpeg, poppler-utils)"
fi

# Audiveris: the official release, unpacked beside the session (it brings its own Java)
if [ ! -x "$TOOLS/audiveris/opt/audiveris/bin/Audiveris" ]; then
  curl -fsSL -o "$TOOLS/audiveris.deb" https://github.com/Audiveris/audiveris/releases/download/5.11.0/Audiveris-5.11.0-ubuntu24.04-x86_64.deb
  dpkg-deb -x "$TOOLS/audiveris.deb" "$TOOLS/audiveris" && rm "$TOOLS/audiveris.deb"
fi

# homr in an environment of its own (its requirements differ from the pipeline's); it fetches its models on first use
if [ ! -x "$TOOLS/homr-venv/bin/homr" ]; then
  python3 -m venv "$TOOLS/homr-venv"
  "$TOOLS/homr-venv/bin/pip" install -q "homr[cpu]==0.7.1"
fi

# the pipeline's own requirements
python3 -m pip install -q -r "$(dirname "$0")/../requirements.txt"

cat > "$TOOLS/env.sh" <<ENV
export PATH="$TOOLS/audiveris/opt/audiveris/bin:\$PATH"
export CSA_HOMR="$TOOLS/homr-venv/bin/homr"
ENV
echo "ready: source $TOOLS/env.sh"
