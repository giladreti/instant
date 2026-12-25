#!/usr/bin/env python3
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.connect(".sdk/ida/sock")
s.sendall((json.dumps(sys.argv[1:]) + "\n").encode())
while b := s.recv(1 << 20): sys.stdout.buffer.write(b)
