"""Machine-local, git-ignored files (tunedeck android/local.properties) follow the repo into worktrees."""

from pathlib import Path

from runnerfakes import Env, make_repo, sh
from todoimpl.runner import worktree

LOCAL = "chaquopy.buildPython=/usr/bin/python3\n"


def _repo_with_local(world: Env, ignore: str = "/local.properties\n") -> Path:
    """Return a clone whose android/ dir ignores local.properties and holds a machine-local copy."""
    repo = make_repo(world, files={".gitignore": "x\n"})
    (repo / "android").mkdir()
    (repo / "android" / ".gitignore").write_text(ignore, encoding="utf-8")
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "android")
    sh(repo, "git", "push", "-q", "origin", "main")
    (repo / "android" / "local.properties").write_text(LOCAL, encoding="utf-8")
    return repo


def test_t1860_worktree_gets_the_machine_local_properties(world: Env) -> None:
    repo = _repo_with_local(world)
    wt = worktree.add(repo, world.root, "abcd1234-0")
    assert (wt.path / "android" / "local.properties").read_text(encoding="utf-8") == LOCAL
    assert sh(wt.path, "git", "status", "--porcelain") == ""  # ignored: it can never be committed


def test_local_properties_never_overwrite_or_follow_other_files(world: Env) -> None:
    repo = _repo_with_local(world)
    (repo / "android" / "secret.txt").write_text("nope\n", encoding="utf-8")
    wt = worktree.add(repo, world.root, "abcd1234-0")
    (wt.path / "android" / "local.properties").write_text("mine\n", encoding="utf-8")
    worktree.add(repo, world.root, "abcd1234-0")  # reuse: the worktree's own copy stays
    assert (wt.path / "android" / "local.properties").read_text(encoding="utf-8") == "mine\n"
    assert not (wt.path / "android" / "secret.txt").exists()


def test_local_properties_not_ignored_are_not_copied(world: Env) -> None:
    """A copy that git does not ignore would show up in `git add -A` and be shipped."""
    repo = _repo_with_local(world, ignore="# nothing ignored\n")
    wt = worktree.add(repo, world.root, "abcd1234-0")
    assert not (wt.path / "android" / "local.properties").exists()


def test_a_repo_without_local_properties_is_untouched(world: Env) -> None:
    wt = worktree.add(make_repo(world), world.root, "abcd1234-0")
    assert not list(wt.path.rglob("local.properties"))


def test_t2687_nested_app_gets_signing_and_firebase_local(world: Env) -> None:
    """An app under app/android (digital-wellbeing, tutor, signal-bot) gets key.properties and firebase_local.

    Without them a board worktree's phone_deploy stops at exit 36 and `flutter test` cannot compile, so the
    live check of every such ticket waited on kuhy (T2687, card 3ee7a119-0).
    """
    repo = make_repo(world, files={".gitignore": "x\n"})
    (repo / "app" / "android").mkdir(parents=True)
    (repo / "app" / "lib" / "config").mkdir(parents=True)
    (repo / "app" / ".gitignore").write_text("/lib/config/firebase_local.dart\n/build/\n", encoding="utf-8")
    (repo / "app" / "android" / ".gitignore").write_text(
        "key.properties\nlocal.properties\n", encoding="utf-8"
    )
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "app")
    sh(repo, "git", "push", "-q", "origin", "main")
    files = {
        "app/android/key.properties": "storeFile=/k.jks\n",
        "app/android/local.properties": LOCAL,
        "app/lib/config/firebase_local.dart": "const k = 1;\n",
        "app/build/key.properties": "a build tree's copy\n",
    }
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    wt = worktree.add(repo, world.root, "abcd1234-0")
    for rel in list(files)[:3]:
        assert (wt.path / rel).read_text(encoding="utf-8") == files[rel]
    assert not (wt.path / "app" / "build").exists()  # a wholly ignored dir is never walked
    assert sh(wt.path, "git", "status", "--porcelain") == ""


def test_t2687_a_throwaway_signing_key_is_replaced_by_the_main_clones(world: Env) -> None:
    repo = make_repo(world, files={".gitignore": "x\n"})
    (repo / "android").mkdir()
    (repo / "android" / ".gitignore").write_text("key.properties\n", encoding="utf-8")
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "android")
    sh(repo, "git", "push", "-q", "origin", "main")
    (repo / "android" / "key.properties").write_text("storeFile=/real.jks\n", encoding="utf-8")
    wt = worktree.add(repo, world.root, "abcd1234-0")
    (wt.path / "android" / "key.properties").write_text("storeFile=/throwaway.jks\n", encoding="utf-8")
    worktree.add(repo, world.root, "abcd1234-0")
    assert (wt.path / "android" / "key.properties").read_text(encoding="utf-8") == "storeFile=/real.jks\n"
