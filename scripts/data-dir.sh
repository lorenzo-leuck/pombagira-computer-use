# Sourced by the scripts, after they set ROOT: sets DATA, where the downloads go (the Python environments,
# Dexter and the models). The project itself when it can be written, as in a clone; the user's own data folder
# when it cannot, as in /opt after a package installed it. config.data_folder() decides the same way.
if [ -n "${POMBA_DATA:-}" ]; then
  DATA="$POMBA_DATA"
elif [ -w "$ROOT" ]; then
  DATA="$ROOT"
else
  DATA="${XDG_DATA_HOME:-$HOME/.local/share}/pombagira"
fi
