from pathlib import Path
import streamlit as st

from database.schema import init_db
from modules.admin import (
    admin_delete_post,
    change_user_role,
    get_activity_logs_df,
    get_all_posts_df,
    get_all_users_df,
    get_system_stats,
    set_user_block_status,
)
from modules.authentication import (
    change_user_password,
    login_user,
    logout_user,
    register_user,
    update_user_profile,
    validate_session,
)
from modules.comments import add_comment, delete_comment, get_comments_for_post
from modules.likes import get_post_likes, has_user_liked, toggle_like
from modules.notifications import (
    broadcast_announcement,
    get_unread_count,
    get_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)
from modules.posts import create_post, delete_post, edit_post, get_posts
from modules.users import (
    ONLINE_TIMEOUT_SECONDS,
    get_all_users_status,
    get_online_users,
    update_heartbeat,
)
from utils.helpers import (
    BASE_DIR,
    LOGO_PATH,
    POST_CATEGORIES,
    UPLOADS_DIR,
    ensure_directories,
    format_timestamp,
    time_ago,
)
from utils.lan_network import (
    get_client_ip,
    get_firewall_instructions,
    get_server_lan_ip,
    is_private_lan_ip,
)
from utils.security import validate_and_save_image

# Page configuration
st.set_page_config(
    page_title="LANConnect | Private LAN Social & Collaboration",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Initialize database & directories once
ensure_directories()
init_db()

# Custom CSS for clean social-media card styling
st.markdown(
    """
    <style>
    .post-card {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 16px 18px;
        margin-bottom: 14px;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
    }
    .post-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 8px;
    }
    .badge-cat {
        background-color: #eff6ff;
        color: #1d4ed8;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
    }
    .badge-admin {
        background-color: #fef3c7;
        color: #b45309;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 0.72rem;
        font-weight: 700;
        margin-left: 6px;
    }
    .online-pill {
        background-color: #ecfdf5;
        color: #047857;
        border: 1px solid #a7f3d0;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 600;
        display: inline-block;
    }
    .comment-box {
        background-color: #f8fafc;
        border-left: 3px solid #3b82f6;
        padding: 8px 12px;
        border-radius: 6px;
        margin-bottom: 6px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_session_defaults() -> None:
    defaults = {
        "session_token": None,
        "nav_page": "Home",
        "editing_post_id": None,
        "confirm_delete_post_id": None,
        "auto_refresh": True,
        "refresh_interval": 8,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_session_defaults()


def render_auth_screen(server_ip: str, client_ip: str) -> None:
    """Renders the Login & Registration screen for unauthenticated LAN users."""
    col_left, col_center, col_right = st.columns([1, 1.4, 1])
    with col_center:
        header_c1, header_c2 = st.columns([1, 4])
        with header_c1:
            if LOGO_PATH.exists():
                st.image(str(LOGO_PATH), width=72)
        with header_c2:
            st.title("LANConnect")
            st.caption("Private Local Area Network Social & Collaboration Hub")

        st.info(
            f"📡 **Host Server LAN URL:** `http://{server_ip}:8501`  |  "
            f"**Your Client IP:** `{client_ip}`"
        )

        tab_login, tab_register = st.tabs(["🔐 Login", "📝 Register New Account"])

        with tab_login:
            with st.form("login_form", clear_on_submit=False):
                username = st.text_input("Username", placeholder="Enter your username")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign In to LANConnect", use_container_width=True, type="primary")
                if submitted:
                    ok, msg, payload = login_user(username, password, client_ip=client_ip)
                    if ok and payload:
                        st.session_state["session_token"] = payload["session_token"]
                        st.session_state["nav_page"] = "Home"
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

            with st.expander("ℹ️ Default Administrator Credentials (First-Time Setup)"):
                st.markdown(
                    "- **Username:** `admin`\n"
                    "- **Password:** `Admin@1234`\n"
                    "- *(Change this password inside **Profile** after logging in.)*"
                )

        with tab_register:
            with st.form("register_form", clear_on_submit=True):
                reg_username = st.text_input("Choose Username *", placeholder="e.g., arun_kumar")
                reg_fullname = st.text_input("Full Name *", placeholder="e.g., Arun Kumar")
                reg_password = st.text_input("Password * (min 6 chars)", type="password")
                reg_confirm = st.text_input("Confirm Password *", type="password")
                reg_bio = st.text_area("Short Bio (optional)", placeholder="Department, role, or status...")
                reg_submit = st.form_submit_button("Create Account", use_container_width=True, type="primary")

                if reg_submit:
                    if reg_password != reg_confirm:
                        st.error("Passwords do not match.")
                    else:
                        ok, msg = register_user(
                            username=reg_username,
                            full_name=reg_fullname,
                            password=reg_password,
                            bio=reg_bio,
                            ip_address=client_ip,
                        )
                        if ok:
                            st.success(msg)
                        else:
                            st.error(msg)


def render_post_card(post: dict, current_user: dict, key_prefix: str = "feed") -> None:
    """Renders an individual post with image, likes, comments, edit, and delete controls."""
    post_id = post["id"]
    is_owner = post["user_id"] == current_user["user_id"]
    is_admin = current_user["role"] == "admin"
    can_modify = is_owner or is_admin

    with st.container(border=True):
        # Top row: Author + Role badge + Timestamp + Category
        top_c1, top_c2 = st.columns([3, 1.5])
        with top_c1:
            admin_badge = '<span class="badge-admin">ADMIN</span>' if post["author_role"] == "admin" else ""
            edited_tag = " • *(edited)*" if post["updated_at"] else ""
            st.markdown(
                f"**{post['full_name']}** (`@{post['username']}`) {admin_badge}<br>"
                f"<span style='color:#64748b;font-size:0.82rem;'>"
                f"🕒 {format_timestamp(post['created_at'])} ({time_ago(post['created_at'])}){edited_tag}</span>",
                unsafe_allow_html=True,
            )
        with top_c2:
            st.markdown(
                f"<div style='text-align:right;'><span class='badge-cat'>{post['category']}</span></div>",
                unsafe_allow_html=True,
            )

        # Post Body or Inline Edit Form
        if st.session_state["editing_post_id"] == post_id and can_modify:
            with st.form(f"{key_prefix}_edit_form_{post_id}"):
                new_cat = st.selectbox(
                    "Category",
                    POST_CATEGORIES,
                    index=POST_CATEGORIES.index(post["category"]) if post["category"] in POST_CATEGORIES else 0,
                )
                new_text = st.text_area("Edit Post Content", value=post["content"], height=110)
                ec1, ec2 = st.columns(2)
                with ec1:
                    save_btn = st.form_submit_button("💾 Save Changes", type="primary", use_container_width=True)
                with ec2:
                    cancel_btn = st.form_submit_button("Cancel", use_container_width=True)

                if save_btn:
                    ok, msg = edit_post(
                        post_id=post_id,
                        editor_id=current_user["user_id"],
                        editor_role=current_user["role"],
                        category=new_cat,
                        content=new_text,
                    )
                    if ok:
                        st.session_state["editing_post_id"] = None
                        st.toast(msg, icon="✅")
                        st.rerun()
                    else:
                        st.error(msg)
                if cancel_btn:
                    st.session_state["editing_post_id"] = None
                    st.rerun()
        else:
            if post["content"]:
                st.markdown(post["content"])

            if post["image_path"]:
                full_img_path = BASE_DIR / Path(post["image_path"])
                if full_img_path.exists():
                    st.image(str(full_img_path), use_container_width=True)

        # Delete confirmation prompt
        if st.session_state["confirm_delete_post_id"] == post_id and can_modify:
            st.warning("⚠️ Are you sure you want to delete this post? All likes and comments on it will also be deleted.")
            dc1, dc2 = st.columns(2)
            with dc1:
                if st.button("🗑️ Yes, Delete Permanently", key=f"{key_prefix}_confirm_del_{post_id}", type="primary", use_container_width=True):
                    ok, msg = delete_post(
                        post_id=post_id,
                        requester_id=current_user["user_id"],
                        requester_role=current_user["role"],
                    )
                    st.session_state["confirm_delete_post_id"] = None
                    if ok:
                        st.toast(msg, icon="🗑️")
                        st.rerun()
                    else:
                        st.error(msg)
            with dc2:
                if st.button("Cancel", key=f"{key_prefix}_cancel_del_{post_id}", use_container_width=True):
                    st.session_state["confirm_delete_post_id"] = None
                    st.rerun()

        # Action Bar: Like, Comment count, Liked-by expander, Edit, Delete
        liked_by_me = has_user_liked(post_id, current_user["user_id"])
        like_label = f"❤️ Liked ({post['like_count']})" if liked_by_me else f"🤍 Like ({post['like_count']})"

        a1, a2, a3, a4 = st.columns([1.4, 1.4, 1, 1])
        with a1:
            if st.button(like_label, key=f"{key_prefix}_like_{post_id}", use_container_width=True):
                ok, msg, _ = toggle_like(post_id, current_user["user_id"])
                if ok:
                    st.rerun()
                else:
                    st.error(msg)
        with a2:
            st.markdown(f"<div style='padding-top:6px;color:#475569;'>💬 <b>{post['comment_count']}</b> Comments</div>", unsafe_allow_html=True)
        with a3:
            if can_modify:
                if st.button("✏️ Edit", key=f"{key_prefix}_edit_{post_id}", use_container_width=True):
                    st.session_state["editing_post_id"] = post_id
                    st.rerun()
        with a4:
            if can_modify:
                if st.button("🗑️ Delete", key=f"{key_prefix}_del_{post_id}", use_container_width=True):
                    st.session_state["confirm_delete_post_id"] = post_id
                    st.rerun()

        # Display usernames who liked this post
        likers = get_post_likes(post_id)
        if likers:
            preview_likers = ", ".join(likers[:8])
            extra = f" and {len(likers) - 8} more" if len(likers) > 8 else ""
            st.caption(f"👍 Liked by: **{preview_likers}{extra}**")

        # Comments section
        with st.expander(f"💬 View & Add Comments ({post['comment_count']})", expanded=False):
            comments = get_comments_for_post(post_id)
            if not comments:
                st.caption("No comments yet. Start the discussion!")
            else:
                for c in comments:
                    cc1, cc2 = st.columns([5, 1])
                    with cc1:
                        st.markdown(
                            f"<div class='comment-box'>"
                            f"<b>{c['full_name']}</b> (<code>@{c['username']}</code>) "
                            f"<span style='color:#64748b;font-size:0.78rem;'>• {time_ago(c['created_at'])}</span><br>"
                            f"{c['content']}</div>",
                            unsafe_allow_html=True,
                        )
                    with cc2:
                        if c["user_id"] == current_user["user_id"] or is_admin:
                            if st.button("✖", key=f"{key_prefix}_del_c_{c['id']}", help="Delete comment"):
                                ok, msg = delete_comment(
                                    comment_id=c["id"],
                                    requester_id=current_user["user_id"],
                                    requester_role=current_user["role"],
                                )
                                if ok:
                                    st.rerun()
                                else:
                                    st.error(msg)

            with st.form(f"{key_prefix}_comment_form_{post_id}", clear_on_submit=True):
                c_input = st.text_input("Write a comment...", label_visibility="collapsed", placeholder="Write a comment...")
                c_submit = st.form_submit_button("Post Comment")
                if c_submit:
                    ok, msg, _ = add_comment(post_id, current_user["user_id"], c_input)
                    if ok:
                        st.rerun()
                    else:
                        st.error(msg)


def render_create_post_box(current_user: dict) -> None:
    """Renders the Create Post card at the top of the Home feed."""
    with st.container(border=True):
        st.subheader("✍️ Create a Post")
        with st.form("create_post_form", clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            with c1:
                post_text = st.text_area(
                    "Share an update, question, or announcement with your LAN team...",
                    height=95,
                    label_visibility="collapsed",
                    placeholder="What's happening on the network today?",
                )
            with c2:
                category = st.selectbox("Category", POST_CATEGORIES)
                uploaded_img = st.file_uploader(
                    "Attach Image (PNG/JPG/WEBP, max 5MB)",
                    type=["png", "jpg", "jpeg", "webp"],
                )

            submit_post = st.form_submit_button("🚀 Publish Post", type="primary", use_container_width=True)
            if submit_post:
                saved_img_path = None
                if uploaded_img is not None:
                    ok_img, res_img = validate_and_save_image(uploaded_img, UPLOADS_DIR)
                    if not ok_img:
                        st.error(res_img)
                        return
                    saved_img_path = res_img

                ok, msg, _ = create_post(
                    user_id=current_user["user_id"],
                    category=category,
                    content=post_text,
                    image_path=saved_img_path,
                )
                if ok:
                    st.toast(msg, icon="🚀")
                    st.rerun()
                else:
                    st.error(msg)


def render_right_panel(current_user: dict, server_ip: str) -> None:
    """Renders Online Users, Recent Notifications, and LAN Info in the right column."""
    online_users = get_online_users()
    unread_cnt = get_unread_count(current_user["user_id"])

    # 1. Online Users Card
    with st.container(border=True):
        st.markdown(f"### 🟢 Online Users ({len(online_users)})")
        if not online_users:
            st.caption("No active users.")
        else:
            for u in online_users:
                role_tag = " 🛡️" if u["role"] == "admin" else ""
                you_tag = " *(You)*" if u["id"] == current_user["user_id"] else ""
                st.markdown(f"• **{u['full_name']}** (`@{u['username']}`){role_tag}{you_tag}")

    # 2. Recent Notifications Card
    with st.container(border=True):
        nc1, nc2 = st.columns([3, 1.5])
        with nc1:
            st.markdown(f"### 🔔 Alerts ({unread_cnt})")
        with nc2:
            if unread_cnt > 0:
                if st.button("Read All", key="right_mark_all_read", use_container_width=True):
                    mark_all_notifications_read(current_user["user_id"])
                    st.rerun()

        notifs = get_user_notifications(current_user["user_id"], limit=6)
        if not notifs:
            st.caption("You're all caught up!")
        else:
            for n in notifs:
                prefix = "🔵 " if n["is_read"] == 0 else "⚪ "
                st.markdown(
                    f"<div style='font-size:0.84rem;margin-bottom:6px;'>"
                    f"{prefix}{n['message']} <span style='color:#94a3b8;'>({time_ago(n['created_at'])})</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

    # 3. LAN Server Information Card
    with st.container(border=True):
        st.markdown("### 🌐 LAN Network Info")
        st.markdown(
            f"- **Server URL:** `http://{server_ip}:8501`\n"
            f"- **Database:** Shared SQLite (WAL)\n"
            f"- **Inactivity Timeout:** `{ONLINE_TIMEOUT_SECONDS}s`"
        )


def render_admin_dashboard(current_user: dict, server_ip: str) -> None:
    """Renders the restricted Administrator Dashboard."""
    if current_user["role"] != "admin":
        st.error("🚫 Access Denied: Only administrators can view this page.")
        return

    st.header("🛡️ Administrator Control Center")
    stats = get_system_stats()

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Users", stats["total_users"])
    m2.metric("Online Now", stats["online_users"])
    m3.metric("Blocked Users", stats["blocked_users"])
    m4.metric("Total Posts", stats["total_posts"])
    m5.metric("Total Comments", stats["total_comments"])

    st.divider()
    tab_users, tab_posts, tab_announce, tab_logs, tab_fw = st.tabs(
        [
            "👥 User Management",
            "📝 Post Moderation",
            "📢 Broadcast Announcement",
            "📜 Activity Logs",
            "🔥 LAN Firewall Setup",
        ]
    )

    with tab_users:
        st.subheader("Registered LAN Users")
        users_df = get_all_users_df()
        st.dataframe(users_df.drop(columns=["IsBlocked"], errors="ignore"), use_container_width=True, hide_index=True)

        st.markdown("#### Manage User Access & Roles")
        if not users_df.empty:
            user_options = {
                f"#{row['ID']} - {row['Username']} ({row['Role']} | {row['AccountState']})": int(row["ID"])
                for _, row in users_df.iterrows()
            }
            selected_label = st.selectbox("Select User", list(user_options.keys()))
            target_id = user_options[selected_label]

            uc1, uc2, uc3, uc4 = st.columns(4)
            with uc1:
                if st.button("🚫 Block User", use_container_width=True):
                    ok, msg = set_user_block_status(current_user["user_id"], target_id, block=True)
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.rerun()
            with uc2:
                if st.button("✅ Unblock User", use_container_width=True):
                    ok, msg = set_user_block_status(current_user["user_id"], target_id, block=False)
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.rerun()
            with uc3:
                if st.button("⬆️ Make Admin", use_container_width=True):
                    ok, msg = change_user_role(current_user["user_id"], target_id, "admin")
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.rerun()
            with uc4:
                if st.button("⬇️ Set Normal User", use_container_width=True):
                    ok, msg = change_user_role(current_user["user_id"], target_id, "user")
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.rerun()

    with tab_posts:
        st.subheader("Moderate All Posts")
        posts_df = get_all_posts_df()
        st.dataframe(posts_df, use_container_width=True, hide_index=True)

        if not posts_df.empty:
            post_choices = {
                f"Post #{row['PostID']} by @{row['Author']} [{row['Category']}]: {row['Preview']}": int(row["PostID"])
                for _, row in posts_df.iterrows()
            }
            sel_post = st.selectbox("Select Post to Remove", list(post_choices.keys()))
            reason = st.text_input("Moderation Reason", value="Inappropriate or off-topic content")
            if st.button("🗑️ Delete Selected Post", type="primary"):
                ok, msg = admin_delete_post(current_user["user_id"], post_choices[sel_post], reason=reason)
                (st.success if ok else st.error)(msg)
                if ok:
                    st.rerun()

    with tab_announce:
        st.subheader("Send Network-Wide Announcement")
        with st.form("admin_broadcast_form", clear_on_submit=True):
            ann_msg = st.text_area("Announcement Message", placeholder="Important notice for all LAN users...")
            if st.form_submit_button("📢 Broadcast to All Users", type="primary"):
                if not ann_msg.strip():
                    st.error("Announcement message cannot be empty.")
                else:
                    broadcast_announcement(current_user["user_id"], current_user["username"], ann_msg.strip())
                    st.success("Announcement sent to all active LAN users!")

    with tab_logs:
        st.subheader("Security & Application Activity Logs")
        logs_df = get_activity_logs_df(limit=250)
        st.dataframe(logs_df, use_container_width=True, hide_index=True)

    with tab_fw:
        st.subheader("Windows Defender Firewall LAN Restriction")
        st.markdown(
            f"Run the following commands in **Administrator Command Prompt (CMD)** on the host PC (`{server_ip}`) "
            "to allow only your local subnet and block external traffic:"
        )
        subnet_input = st.text_input("Your LAN Subnet (CIDR)", value="192.168.1.0/24")
        st.code(get_firewall_instructions(port=8501, subnet=subnet_input), language="bat")


def main() -> None:
    server_ip = get_server_lan_ip()
    client_ip = get_client_ip()

    if not is_private_lan_ip(client_ip):
        st.error(f"🚫 Network Access Restricted: Public IP `{client_ip}` is not permitted on LANConnect.")
        st.stop()

    # Validate current session
    current_user = validate_session(st.session_state["session_token"])
    if not current_user:
        st.session_state["session_token"] = None
        render_auth_screen(server_ip=server_ip, client_ip=client_ip)
        return

    # Record heartbeat so online status stays live
    update_heartbeat(current_user["session_token"], current_user["user_id"])

    # LEFT NAVIGATION SIDEBAR
    with st.sidebar:
        sc1, sc2 = st.columns([1, 3])
        with sc1:
            if LOGO_PATH.exists():
                st.image(str(LOGO_PATH), width=52)
        with sc2:
            st.markdown("### LANConnect")
            st.caption(f"@{current_user['username']}")

        online_list = get_online_users()
        unread_count = get_unread_count(current_user["user_id"])
        st.markdown(f"<span class='online-pill'>🟢 {len(online_list)} Users Online</span>", unsafe_allow_html=True)
        st.divider()

        nav_items = [
            "Home",
            "My Posts",
            f"Notifications ({unread_count})" if unread_count > 0 else "Notifications",
            "Online Users",
            "Profile",
        ]
        if current_user["role"] == "admin":
            nav_items.append("Admin Dashboard")

        for item in nav_items:
            base_name = "Notifications" if item.startswith("Notifications") else item
            btn_type = "primary" if st.session_state["nav_page"] == base_name else "secondary"
            if st.button(item, key=f"nav_{base_name}", use_container_width=True, type=btn_type):
                st.session_state["nav_page"] = base_name
                st.rerun()

        st.divider()
        st.session_state["auto_refresh"] = st.toggle(
            "🔄 Live Feed Auto-Refresh",
            value=st.session_state["auto_refresh"],
            help="Automatically syncs new posts, likes, comments, and online users every 8 seconds.",
        )
        if st.button("⚡ Refresh Now", use_container_width=True):
            st.rerun()

        st.divider()
        if st.button("🚪 Logout", use_container_width=True):
            logout_user(current_user["session_token"])
            st.session_state["session_token"] = None
            st.session_state["nav_page"] = "Home"
            st.rerun()

    # MAIN ROUTING
    active_page = st.session_state["nav_page"]

    if active_page == "Admin Dashboard":
        render_admin_dashboard(current_user, server_ip=server_ip)
        return

    # 2-Column Layout: Main Content (Left/Center) + Live Status Panel (Right)
    col_main, col_right = st.columns([2.6, 1.1])

    with col_main:
        if active_page == "Home":
            st.markdown(f"## 👋 Welcome, {current_user['full_name']}")
            render_create_post_box(current_user)

            # Filter & Search Bar
            fc1, fc2 = st.columns([1.2, 2])
            with fc1:
                selected_cat = st.selectbox("Filter by Category", ["All"] + POST_CATEGORIES)
            with fc2:
                search_text = st.text_input("Search posts or users...", placeholder="Type keyword...")

            refresh_interval = st.session_state["refresh_interval"] if st.session_state["auto_refresh"] else None

            @st.fragment(run_every=refresh_interval)
            def live_feed_fragment() -> None:
                posts = get_posts(category_filter=selected_cat, search_query=search_text, limit=50)
                st.markdown(f"### 📰 Recent Posts ({len(posts)})")
                if not posts:
                    st.info("No posts match your filter yet. Create the first post above!")
                else:
                    for p in posts:
                        render_post_card(p, current_user, key_prefix="home")

            live_feed_fragment()

        elif active_page == "My Posts":
            st.markdown("## 📂 My Posts")
            my_posts = get_posts(author_id=current_user["user_id"], limit=100)
            if not my_posts:
                st.info("You haven't published any posts yet. Head to **Home** to share your first post!")
            else:
                for p in my_posts:
                    render_post_card(p, current_user, key_prefix="myposts")

        elif active_page == "Notifications":
            nc1, nc2 = st.columns([3, 1])
            with nc1:
                st.markdown("## 🔔 Notifications")
            with nc2:
                if st.button("✅ Mark All Read", use_container_width=True):
                    mark_all_notifications_read(current_user["user_id"])
                    st.rerun()

            all_notifs = get_user_notifications(current_user["user_id"], limit=50)
            if not all_notifs:
                st.info("No notifications yet.")
            else:
                for n in all_notifs:
                    with st.container(border=True):
                        c1, c2 = st.columns([4, 1])
                        with c1:
                            status_badge = "🔵 **NEW** — " if n["is_read"] == 0 else ""
                            st.markdown(f"{status_badge}{n['message']}")
                            st.caption(f"🕒 {format_timestamp(n['created_at'])} ({time_ago(n['created_at'])})")
                        with c2:
                            if n["is_read"] == 0:
                                if st.button("Mark Read", key=f"read_n_{n['id']}", use_container_width=True):
                                    mark_notification_read(n["id"], current_user["user_id"])
                                    st.rerun()

        elif active_page == "Online Users":
            st.markdown("## 👥 LAN Directory & Online Status")
            all_users = get_all_users_status()
            for u in all_users:
                with st.container(border=True):
                    u1, u2 = st.columns([3, 1.2])
                    with u1:
                        role_label = " 🛡️ Admin" if u["role"] == "admin" else " Member"
                        st.markdown(f"**{u['full_name']}** (`@{u['username']}`) • *{role_label}*")
                        if u["bio"]:
                            st.caption(u["bio"])
                    with u2:
                        if u["is_blocked"] == 1:
                            st.error("🚫 Blocked")
                        elif u["is_online"]:
                            st.success("🟢 Online")
                        else:
                            st.caption(f"⚪ Offline ({time_ago(u['last_seen'])})")

        elif active_page == "Profile":
            st.markdown("## 👤 My Profile")
            with st.container(border=True):
                st.markdown(f"**User ID:** `{current_user['user_id']}`")
                st.markdown(f"**Username:** `@{current_user['username']}`")
                st.markdown(f"**Role:** `{current_user['role'].upper()}`")
                st.markdown(f"**Member Since:** `{format_timestamp(current_user['created_at'])}`")

                with st.form("profile_update_form"):
                    new_name = st.text_input("Full Name", value=current_user["full_name"])
                    new_bio = st.text_area("Bio", value=current_user["bio"] or "")
                    if st.form_submit_button("💾 Update Profile", type="primary"):
                        ok, msg = update_user_profile(current_user["user_id"], new_name, new_bio)
                        (st.success if ok else st.error)(msg)
                        if ok:
                            st.rerun()

            with st.container(border=True):
                st.subheader("🔑 Change Password")
                with st.form("change_pw_form", clear_on_submit=True):
                    cur_pw = st.text_input("Current Password", type="password")
                    new_pw = st.text_input("New Password (min 6 chars)", type="password")
                    conf_pw = st.text_input("Confirm New Password", type="password")
                    if st.form_submit_button("Update Password"):
                        if new_pw != conf_pw:
                            st.error("New passwords do not match.")
                        else:
                            ok, msg = change_user_password(current_user["user_id"], cur_pw, new_pw)
                            (st.success if ok else st.error)(msg)

    with col_right:
        refresh_interval = st.session_state["refresh_interval"] if st.session_state["auto_refresh"] else None

        @st.fragment(run_every=refresh_interval)
        def live_right_panel_fragment() -> None:
            render_right_panel(current_user, server_ip=server_ip)

        live_right_panel_fragment()


if __name__ == "__main__":
    main()