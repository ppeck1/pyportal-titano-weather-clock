"""Enable the dedicated dashboard data port alongside the console."""
import usb_cdc

usb_cdc.enable(console=True, data=True)
