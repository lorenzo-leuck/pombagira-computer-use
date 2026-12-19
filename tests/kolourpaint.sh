#!/usr/bin/env bash
# The installed KolourPaint snap without its sandbox, which cannot reach the hidden session. For tests only.
A=/snap/kolourpaint/current K=/snap/kf6-core24/current B=/snap/core24/current L=x86_64-linux-gnu
export QT_PLUGIN_PATH=$K/usr/lib/$L/qt6/plugins:$K/usr/lib/$L/plugins QT_QPA_PLATFORM=wayland LC_ALL=C.UTF-8
export XDG_DATA_DIRS=$A/usr/share:$K/usr/share:/usr/share XDG_CONFIG_DIRS=$K/etc/xdg QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1
export QT_QUICK_BACKEND=software QT_XCB_GL_INTEGRATION=none LIBGL_ALWAYS_SOFTWARE=1
exec $B/usr/lib64/ld-linux-x86-64.so.2 --library-path "$A/usr/lib/$L:$K/usr/lib/$L:$K/usr/lib/$L/blas:$K/usr/lib/$L/lapack:$K/usr/lib/$L/pulseaudio:$B/usr/lib/$L:/snap/mesa-2404/current/usr/lib/$L" \
  $A/usr/bin/kolourpaint "$@"
