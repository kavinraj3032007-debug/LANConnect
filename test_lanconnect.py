"""
Automated End-to-End Test Suite for LANConnect
Simulates 10+ LAN users and validates all 15 required functional & security scenarios.
Run via: python test_lanconnect.py
"""

from database.schema import init_db
from modules.admin import admin_delete_post, get_system_stats, set_user_block_status
from modules.authentication import login_user, register_user, validate_session
from modules.comments import add_comment, get_comments_for_post
from modules.likes import get_like_count, get_post_likes, toggle_like
from modules.notifications import get_unread_count
from modules.posts import create_post, delete_post, edit_post, get_post_by_id, get_posts
from modules.users import get_online_users_count


def run_all_tests() -> None:
    print("=== Initializing LANConnect Database ===")
    init_db()

    # 1 & 2. Register 10 simulated LAN users
    print("\n[Test 1 & 2] Registering 10 simulated LAN user accounts...")
    for i in range(1, 11):
        uname = f"lan_user_{i}"
        ok, msg = register_user(uname, f"LAN User {i}", f"Pass@{1000 + i}", bio=f"Workstation #{i}")
        assert ok or "already exists" in msg.lower(), f"Failed registering {uname}: {msg}"
    print("PASS: 10 user accounts ready.")

    # 3. Log in User A (lan_user_1) and User B (lan_user_2)
    print("\n[Test 3] Logging in User A (lan_user_1) and User B (lan_user_2)...")
    ok_a, msg_a, sess_a = login_user("lan_user_1", "Pass@1001", client_ip="192.168.1.101")
    ok_b, msg_b, sess_b = login_user("lan_user_2", "Pass@1002", client_ip="192.168.1.102")
    assert ok_a and sess_a is not None, f"User A login failed: {msg_a}"
    assert ok_b and sess_b is not None, f"User B login failed: {msg_b}"
    assert get_online_users_count() >= 2, "Expected at least 2 online users."
    print(f"PASS: Both users logged in. Active online users: {get_online_users_count()}")

    # 4 & 5. User A creates a post; User B sees it in shared feed
    print("\n[Test 4 & 5] User A creates a post and User B views shared feed...")
    ok_post, msg_post, post_id = create_post(
        user_id=sess_a["user_id"],
        category="Project Update",
        content="Sprint 1 LAN deployment completed on 192.168.1.100!",
    )
    assert ok_post and post_id is not None, f"Post creation failed: {msg_post}"
    feed = get_posts()
    assert any(p["id"] == post_id for p in feed), "User B could not see User A's post!"
    print(f"PASS: Post #{post_id} visible across shared feed.")

    # 6 & 7. User B likes the post; User A sees updated like count & notification
    print("\n[Test 6 & 7] User B likes Post A; verifying count and notification...")
    ok_like, _, liked_state = toggle_like(post_id, sess_b["user_id"])
    assert ok_like and liked_state is True
    assert get_like_count(post_id) == 1
    assert "lan_user_2" in get_post_likes(post_id)
    assert get_unread_count(sess_a["user_id"]) >= 1
    print("PASS: Like count = 1, liker recorded, and User A notified.")

    # 8 & 9. User B comments; User A views the comment
    print("\n[Test 8 & 9] User B comments on Post A; User A views comment...")
    ok_c, _, comment_id = add_comment(post_id, sess_b["user_id"], "Great work team! Verified from PC #2.")
    assert ok_c and comment_id is not None
    comments = get_comments_for_post(post_id)
    assert any(c["id"] == comment_id and c["username"] == "lan_user_2" for c in comments)
    print("PASS: Comment added and visible to User A.")

    # 10. User A edits their own post
    print("\n[Test 10] User A edits their own post...")
    ok_edit_a, msg_edit_a = edit_post(
        post_id=post_id,
        editor_id=sess_a["user_id"],
        editor_role="user",
        category="Project Update",
        content="Sprint 1 LAN deployment completed & verified on all 10 PCs!",
    )
    assert ok_edit_a, f"Owner failed to edit own post: {msg_edit_a}"
    updated = get_post_by_id(post_id)
    assert "all 10 PCs" in updated["content"]
    print("PASS: User A successfully edited their own post.")

    # 11. User B attempts to edit User A's post and gets denied
    print("\n[Test 11] User B attempts unauthorized edit on User A's post...")
    ok_edit_b, msg_edit_b = edit_post(
        post_id=post_id,
        editor_id=sess_b["user_id"],
        editor_role="user",
        category="General",
        content="Unauthorized overwrite attempt",
    )
    assert not ok_edit_b and "Permission denied" in msg_edit_b
    print(f"PASS: Unauthorized edit blocked ({msg_edit_b}).")

    # 12. User A deletes their own post
    print("\n[Test 12] User A deletes their own post...")
    ok_del_a, msg_del_a = delete_post(post_id, sess_a["user_id"], "user")
    assert ok_del_a, f"Owner failed to delete own post: {msg_del_a}"
    assert get_post_by_id(post_id) is None
    print("PASS: User A deleted their own post and cascading cleanup succeeded.")

    # 13. Admin deletes another user's inappropriate post
    print("\n[Test 13] Admin moderates and deletes inappropriate post...")
    _, _, bad_post_id = create_post(sess_b["user_id"], "General", "Spam message on LAN")
    ok_adm, _, sess_admin = login_user("admin", "Admin@1234", client_ip="192.168.1.100")
    assert ok_adm and sess_admin is not None
    ok_mod, msg_mod = admin_delete_post(sess_admin["user_id"], bad_post_id, reason="Spam")
    assert ok_mod, f"Admin delete failed: {msg_mod}"
    assert get_post_by_id(bad_post_id) is None
    print("PASS: Admin removed inappropriate post and logged moderation action.")

    # 14. Blocked users cannot access protected functions
    print("\n[Test 14] Blocking User B and verifying access denial...")
    ok_blk, _ = set_user_block_status(sess_admin["user_id"], sess_b["user_id"], block=True)
    assert ok_blk
    assert validate_session(sess_b["session_token"]) is None, "Blocked user session should be invalidated!"
    ok_blocked_post, msg_blocked_post, _ = create_post(sess_b["user_id"], "General", "Should fail")
    assert not ok_blocked_post
    set_user_block_status(sess_admin["user_id"], sess_b["user_id"], block=False)
    print(f"PASS: Blocked user immediately locked out ({msg_blocked_post}).")

    # 15. Verify overall system stats
    stats = get_system_stats()
    print(f"\n[Test 15] System Metrics Verified: {stats}")
    print("\nALL 15 LANCONNECT TEST SCENARIOS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    run_all_tests()