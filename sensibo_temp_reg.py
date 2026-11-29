"""
Sensibo Temperature Regulator
==============================
Maintains a target room temperature by adjusting the AC set-point via the
Sensibo API, using the Sensibo pod's built-in room sensor as the reference.
Also manages fan speed based on the AC set-point.

Includes a simple web dashboard for monitoring and log viewing.

Run:
    python sensibo_temp_reg.py

On first run (or if SENSIBO_API_KEY / SENSIBO_DEVICE_ID is blank) you will be
prompted interactively to configure them.
"""

from sensibo_reg.main import main

if __name__ == "__main__":
    main()
