[app]
title = Jarvis AI
package.name = jarvisai
package.domain = com.rijan
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0.0
requirements = python3,kivy==2.3.1,requests,pyjnius
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,RECORD_AUDIO
android.api = 35
android.minapi = 23
android.archs = arm64-v8a
android.accept_sdk_license = True
android.private_storage = True
android.allow_backup = False

[buildozer]
log_level = 2
warn_on_root = 1
