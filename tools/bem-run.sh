#!/bin/sh
# bem-run.sh DISC [SECONDS [PROGRAM]]
#
# Run DISC in a private copy of B-Em, as a BBC Master 128 with the Acorn 32016 second
# processor, select its filing system (*ADFS, or *DISC for an .ssd or .dsd) and *RUN PROGRAM (default PROBE), wait SECONDS (default 60),
# then stop it, with sound off. The probe saves its results to DISC, which can then be reported. B-Em's window appears while it runs.
#
# The copy lives in WORK_DIRPATH (default build/bem) and is made from B-Em's build directory,
# BEM_DIRPATH (default ~/Code/b-em), so that the user's own B-Em configuration and CMOS are
# never touched.

set -e
DISC_FILEPATH=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
SECONDS_TO_RUN=${2:-60}
PROGRAM=${3:-PROBE}
case "$DISC_FILEPATH" in
    *.ssd|*.dsd|*.SSD|*.DSD) FILING_SYSTEM='*DISC' ;;
    *) FILING_SYSTEM='*ADFS' ;;
esac
BEM_DIRPATH=${BEM_DIRPATH:-$HOME/Code/b-em}
WORK_DIRPATH=${WORK_DIRPATH:-build/bem}
mkdir -p "$WORK_DIRPATH"
WORK_DIRPATH=$(cd "$WORK_DIRPATH" && pwd)

if [ ! -x "$WORK_DIRPATH/app/b-em" ]; then
    mkdir -p "$WORK_DIRPATH/app" "$WORK_DIRPATH/home/.config/b-em" "$WORK_DIRPATH/home/.local/share"
    (cd "$BEM_DIRPATH" && cp -R b-em roms ddnoise fonts icon cmos.bin cmos350.bin cmosa.bin cmosc.bin \
        "$WORK_DIRPATH/app/")
    # The command line's -t is overridden by the configuration, so select the tube there.
    sed -e '1,3s/^tube=.*$/tube=5/' -e '1s/^model=.*$/model=10/' "$BEM_DIRPATH/b-em.cfg" \
        > "$WORK_DIRPATH/home/.config/b-em/b-em.cfg"
fi
# Silence every sound source: B-Em's macOS audio output can crash at start-up, in Allegro's
# audio callback, and the probes need no sound.
CFG_FILEPATH=$WORK_DIRPATH/home/.config/b-em/b-em.cfg
for KEY in sndinternal sndbeebsid sndmusic5000 snddac sndddnoise sndtape soundpaula; do
    if grep -q "^$KEY=" "$CFG_FILEPATH"; then
        sed -i '' -e "s/^$KEY=.*$/$KEY=false/" "$CFG_FILEPATH"
    else
        sed -i '' -e "/^\[sound\]/a\\
$KEY=false
" "$CFG_FILEPATH"
    fi
done

cd "$WORK_DIRPATH/app"
HOME=$WORK_DIRPATH/home XDG_CONFIG_HOME=$WORK_DIRPATH/home/.config \
XDG_DATA_HOME=$WORK_DIRPATH/home/.local/share \
    ./b-em -log "$WORK_DIRPATH/b-em.log" -m10 -t5 -disc "$DISC_FILEPATH" -sp9 \
        -paste "$FILING_SYSTEM|M*RUN $PROGRAM|M" >"$WORK_DIRPATH/stdout.log" 2>&1 &
PID=$!
sleep "$SECONDS_TO_RUN"
kill "$PID" 2>/dev/null || true
sleep 1
kill -9 "$PID" 2>/dev/null || true
