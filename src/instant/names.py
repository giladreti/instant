"""The names the command line offers. They are here and not with what they stand for, so that help and completion need no NumPy, OpenCV or Numba"""
STITCH = "template", "optflow", "auto", "dynamic", "sdk-ai", "parallax"                                  # render.STITCH
ACCESSORIES = "dive-case-air", "dive-case-water", "lens-guard-a", "lens-guard-s", "lens-guard-as", "nd-filter"     # accessory.TYPES
VIEWS = "perspective", "fisheye", "small-world", "magic-ball", "panini"                                 # view.MODES
TURNS = "yaw", "pitch", "roll", "fov", "distance"
FARTHEST = 1.8                                  # the viewer's largest distance
SLIDERS = "exposure", "highlights", "shadows", "contrast", "brightness", "blackpoint", "saturation", "vibrance", "warmth", "tint", "definition"
FLICKER = "auto", "50", "60"                    # auto: only what is recognised; else the mains, removed without a test
SOUND = "sdk", "copy", "none"
PARTS = "voices", "wind", "rest"                  # of the clip's own sound, as soundclean.py takes it apart
SONGS = ".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma", ".aif", ".aiff"          # what is offered; ffmpeg decides what can be read
GPU = "hevc_vaapi"                              # an encoder in the graphics chip; its H.264 stops at 4096 pixels
DEFRINGE = 50                                   # strength of our own defringe when none is given
