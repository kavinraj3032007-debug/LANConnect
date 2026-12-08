\# LANConnect – Local Area Network Social \& Collaboration Platform



LANConnect is a private, self-hosted social communication and team collaboration platform built entirely in Python using Streamlit and SQLite. It runs on a central host PC on your Local Area Network (LAN) or Wi-Fi and allows multiple LAN users to connect simultaneously via their web browsers.



\## Features

\- \*\*Centralized Multi-User Architecture:\*\* One host server (`0.0.0.0:8501`) with WAL-mode SQLite database shared across all LAN clients.

\- \*\*Secure Authentication:\*\* `bcrypt` password hashing, DB-backed session tokens, role-based access control (`user` / `admin`), and automatic session termination when blocked.

\- \*\*Posts \& Media:\*\* Create text and image posts (validated via Pillow), filter by category, search, edit own posts, and delete own posts with confirmation.

\- \*\*Interactive Engagement:\*\* Real-time like/unlike toggle with liker usernames list, plus threaded comments with author deletion.

\- \*\*Live Feed \& Heartbeat Presence:\*\* Non-disruptive periodic auto-refresh (`@st.fragment`) and deduplicated online user tracking.

\- \*\*Notifications \& Admin Center:\*\* Unread alerts for likes, comments, broadcasts, and admin moderation, plus full user management and audit logs.



\## Quick Start (Windows CMD)

```cmd

cd C:\\Users\\kavin\\Desktop\\LANConnect

venv\\Scripts\\activate

streamlit run app.py --server.address 0.0.0.0 --server.port 8501

