#!/usr/bin/env python3
"""Print the head of c82.cf.java only (SubscriptionLevel helpers H/D/B)."""
import os

p = "claude/src/sources/c82/cf.java"
t = open(p, encoding="utf-8", errors="ignore").read()
print("len", len(t))
print(t[:5200])
