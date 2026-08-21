"""
Simple HTTP server for the Servly frontend.
Clerk OAuth (Google sign-in) requires HTTP/HTTPS, not file:// protocol.

Usage: python serve.py
Then open http://localhost:5500 in your browser.
"""
import http.server
import socketserver

PORT = 5500

Handler = http.server.SimpleHTTPRequestHandler

with socketserver.TCPServer(("", PORT), Handler) as httpd:
    print(f"\n  Servly Frontend running at: http://localhost:{PORT}")
    print(f"  Customer App:    http://localhost:{PORT}/index.html")
    print(f"  Helper Portal:   http://localhost:{PORT}/helper-dashboard.html")
    print(f"\n  Press Ctrl+C to stop.\n")
    httpd.serve_forever()
