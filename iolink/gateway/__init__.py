"""Edge gateway: publishes commissioned ports to SIGMA and forwards their values.

Outbound only. SIGMA is on the public internet and the edge box sits behind NAT
on a plant segment, so nothing here ever listens for SIGMA — the edge always
initiates.
"""
