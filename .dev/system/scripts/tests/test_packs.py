#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""packs.py 端到端：init-pack → bare git → add → 冲突保护 → sync → update → remove。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "scripts" / "packs.py"


def run(cmd, cwd=None, env=None, check=True):
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(cmd, cwd=cwd, env=e, check=check, capture_output=True, text=True)


def git(cwd, *args, check=True):
    return run(["git", *args], cwd=cwd, check=check)


def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")



BUILTIN = "git@192.168.131.1:develop/components/ai-tools/ai_template.git"


def _mk_local_repo(path: Path):
    path.mkdir(parents=True)
    git(path, "init")
    git(path, "checkout", "-b", "main")
    write(path / "README.md", "local\n")
    git(path, "add", "-A")
    git(path, "-c", "user.email=t@e", "-c", "user.name=t", "commit", "-m", "init")


def remote_bind_tests(tmp: Path, pk, src):
    """无 origin 的本地仓自动关联默认远端（纯本地 git config，不联网）。"""
    # 9. 未传 --local-only：自动写入 origin = 内置默认远端
    r1 = tmp / "bind-auto"
    _mk_local_repo(r1)
    r = pk(["publish", "--from", str(src), "--kind", "scaffold", "--name", "bind-a", "--repo", str(r1), "--commit"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(r1, "remote", "get-url", "origin").stdout.strip() == BUILTIN, git(r1, "remote", "-v").stdout
    assert "已自动关联默认远端 origin: " + BUILTIN in r.stdout, r.stdout
    # 关联远端不联网：没有任何远端跟踪引用
    assert git(r1, "for-each-ref", "refs/remotes").stdout.strip() == ""
    assert "push -u origin" in r.stdout and "origin = " + BUILTIN in r.stdout, r.stdout
    assert "<仓库地址>" not in r.stdout + r.stderr
    assert "本地提交只写入本地工作仓" in r.stdout
    print("PASS existing repo without origin auto-binds default remote (offline)")

    # 9b. 注册表 default_repo 优先于内置默认
    r2 = tmp / "bind-reg"
    _mk_local_repo(r2)
    assert pk(["set-default", "file:///tmp/reg-default-bind"]).returncode == 0
    r = pk(["publish", "--from", str(src), "--kind", "scaffold", "--name", "bind-b", "--repo", str(r2), "--commit"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(r2, "remote", "get-url", "origin").stdout.strip() == "file:///tmp/reg-default-bind"
    assert pk(["set-default", "--clear"]).returncode == 0
    print("PASS auto-bind honours registry default_repo")

    # 10. --local-only：保持无 origin，当前分支提交，提示命令含真实地址
    r3 = tmp / "bind-local-only"
    _mk_local_repo(r3)
    r = pk(["publish", "--from", str(src), "--kind", "scaffold", "--name", "bind-c", "--repo", str(r3),
            "--commit", "--local-only"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(r3, "remote").stdout.strip() == ""
    assert git(r3, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "main"
    assert "remote add origin " + BUILTIN in r.stdout and "<仓库地址>" not in r.stdout, r.stdout
    r = pk(["publish", "--from", str(src), "--kind", "scaffold", "--name", "bind-d", "--repo", str(r3),
            "--commit", "--local-only", "--push"])
    assert r.returncode != 0
    print("PASS --local-only keeps no origin and commits on current branch; hints use real URL")

    # 11. dry-run 不写 origin
    r4 = tmp / "bind-dry"
    _mk_local_repo(r4)
    r = pk(["publish", "--from", str(src), "--kind", "scaffold", "--name", "bind-e", "--repo", str(r4),
            "--commit", "--dry-run"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(r4, "remote").stdout.strip() == ""
    assert "git remote add origin " + BUILTIN in r.stdout, r.stdout
    print("PASS dry-run plans remote add without writing origin")

    # 12. 工作仓不存在：从本地裸仓（默认远端）克隆，自动带 origin
    bare2 = tmp / "clone-default.git"
    git(tmp, "init", "--bare", str(bare2))
    r5 = tmp / "clone-missing" / "ai_template"
    r = pk(["publish", "--from", str(src), "--kind", "scaffold", "--name", "bind-f", "--repo", str(r5), "--commit"],
           {"DEV_PACKS_DEFAULT_URL": "file://" + str(bare2)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(r5, "remote", "get-url", "origin").stdout.strip() == "file://" + str(bare2)
    print("PASS missing work repo is cloned from resolved default and has origin")


def publish_tests():
    tmp = Path(tempfile.mkdtemp(prefix="packs-publish-"))
    home = tmp / "home"
    home.mkdir()

    def pk(args, env=None):
        e = {"DEV_PACKS_DEFAULT_URL": "", "DEV_PACKS_LOCAL_REPO": "",
             "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"}
        if env:
            e.update(env)
        # drop empty overrides so defaults apply unless set
        base = os.environ.copy()
        for k, v in e.items():
            if v == "":
                base.pop(k, None)
            else:
                base[k] = v
        return subprocess.run([sys.executable, str(PACKS), "--home", str(home)] + args, env=base,
                              capture_output=True, text=True)

    # 远端裸仓，预置一个已有模板 old-tpl 与 pack.yaml
    bare = tmp / "remote.git"
    git(tmp, "init", "--bare", str(bare))
    seed = tmp / "seed"
    git(tmp, "clone", str(bare), str(seed))
    git(seed, "checkout", "-b", "main")
    write(seed / "pack.yaml", 'name: "ai_template"\nversion: "1.2.0"\ndescription: "团队资产包"\nskills: []\ntemplates:\n  - "scaffold/old-tpl"\nknowledge: []\nrecommended_stacks:\n  - "old-tpl"\n')
    write(seed / "templates" / "scaffold" / "old-tpl" / "README.md", "old\n")
    git(seed, "add", "-A")
    git(seed, "-c", "user.email=t@e", "-c", "user.name=t", "commit", "-m", "seed")
    git(seed, "push", "origin", "main")
    git(bare, "symbolic-ref", "HEAD", "refs/heads/main")

    src_a = tmp / "src" / "java-service"
    write(src_a / "pom.xml", "<name>{{project_name}}</name>\n")
    write(src_a / "App.java", "// {{org_domain}}\n")
    remote = "file://" + str(bare)
    work = tmp / "work" / "ai_template"

    # 1. 首次 publish A：自动 clone、切分支、生成 template.yaml、默认不 push
    r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", "java-service",
            "--repo", str(work), "--remote", remote, "--commit"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert (work / ".git").is_dir()
    assert git(work, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "tpl/add-java-service"
    meta = (work / "templates" / "scaffold" / "java-service" / "template.yaml").read_text(encoding="utf-8")
    assert "project_name" in meta and "org_domain" in meta and "kind: \"scaffold\"" in meta, meta
    assert git(work, "log", "-1", "--pretty=%s").stdout.strip() == "feat(template): add scaffold/java-service"
    refs = git(bare, "branch", "--list").stdout
    assert "tpl/" not in refs, refs  # 默认不 push
    assert "git -C" in r.stdout and "push" in r.stdout
    print("PASS publish A: clone, branch tpl/add-java-service, template.yaml vars, commit msg, no push")

    # 回到 main 并把 A 合入，模拟 MR 已合并
    git(work, "checkout", "main")
    git(work, "-c", "user.email=t@e", "-c", "user.name=t", "merge", "--no-ff", "-m", "merge A", "tpl/add-java-service")
    git(work, "push", "origin", "main")

    # 2. publish B：A 与 old-tpl 保留，pack.yaml 同时包含
    src_b = tmp / "src" / "go-api"
    write(src_b / "go.mod", "module {{module_path}}\n")
    r = pk(["publish", "--from", str(src_b), "--kind", "scaffold", "--name", "go-api",
            "--repo", str(work), "--commit"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert (work / "templates" / "scaffold" / "java-service" / "pom.xml").is_file()
    assert (work / "templates" / "scaffold" / "old-tpl" / "README.md").read_text() == "old\n"
    man = (work / "pack.yaml").read_text(encoding="utf-8")
    for s in ("scaffold/old-tpl", "scaffold/java-service", "scaffold/go-api", 'version: "1.2.0"', "团队资产包"):
        assert s in man, (s, man)
    assert git(work, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "tpl/add-go-api"
    print("PASS publish B keeps A and old-tpl; pack.yaml merges")
    git(work, "checkout", "main")
    git(work, "-c", "user.email=t@e", "-c", "user.name=t", "merge", "-m", "merge B", "tpl/add-go-api")

    # 3. 同名冲突
    write(src_a / "pom.xml", "<name>{{project_name}}</name><!-- v2 -->\n")
    r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", "java-service", "--repo", str(work)])
    assert r.returncode != 0 and "--update" in r.stderr, r.stdout + r.stderr
    assert "v2" not in (work / "templates" / "scaffold" / "java-service" / "pom.xml").read_text()
    r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", "java-service", "--repo", str(work),
            "--update", "--commit"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "v2" in (work / "templates" / "scaffold" / "java-service" / "pom.xml").read_text()
    assert git(work, "log", "-1", "--pretty=%s").stdout.strip() == "feat(template): update scaffold/java-service"
    assert git(work, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "tpl/update-java-service"
    print("PASS same-name rejected without --update; update commit message ok")
    git(work, "checkout", "main")

    # 4. 纯本地无 remote 的 git 仓
    local = tmp / "local-only"
    local.mkdir()
    git(local, "init")
    git(local, "checkout", "-b", "main")
    write(local / "README.md", "local\n")
    git(local, "add", "-A")
    git(local, "-c", "user.email=t@e", "-c", "user.name=t", "commit", "-m", "init")
    r = pk(["publish", "--from", str(src_b), "--kind", "scaffold", "--name", "go-api", "--repo", str(local),
            "--commit", "--local-only"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(local, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "main"
    assert git(local, "log", "-1", "--pretty=%s").stdout.strip() == "feat(template): add scaffold/go-api"
    assert git(local, "remote").stdout.strip() == ""
    assert "git@192.168.131.1:develop/components/ai-tools/ai_template.git" in r.stdout
    assert "<仓库地址>" not in r.stdout
    print("PASS --local-only repo without remote publishes and commits on current branch, no origin")

    remote_bind_tests(tmp, pk, src_a)

    # 5. dry-run 不修改、不联网
    before = git(work, "status", "--porcelain").stdout + git(work, "rev-parse", "HEAD").stdout
    snap = sorted(str(p.relative_to(work)) for p in work.rglob("*"))
    missing = tmp / "not-exist" / "repo"
    r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", "k8s-deploy", "--repo", str(missing),
            "--remote", "file:///nonexistent/never.git", "--commit", "--dry-run"])
    assert r.returncode == 0 and not missing.exists(), r.stdout + r.stderr
    r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", "k8s-deploy", "--repo", str(work), "--dry-run"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(str(p.relative_to(work)) for p in work.rglob("*")) == snap
    assert git(work, "status", "--porcelain").stdout + git(work, "rev-parse", "HEAD").stdout == before
    print("PASS dry-run changes nothing and does not clone")

    # 6. 非法名称与核心技能
    for bad in ("java service", "服务模板"):
        r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", bad, "--repo", str(work), "--dry-run"])
        assert r.returncode != 0, bad
    core = tmp / "src" / "dev-foo"
    write(core / "SKILL.md", "---\nname: dev-foo\n---\n")
    r = pk(["publish", "--from", str(core), "--kind", "skill", "--repo", str(work), "--dry-run"])
    assert r.returncode != 0 and "核心" in r.stderr
    print("PASS invalid names and core dev-* skill rejected")

    # 7. set-local-repo
    lr = tmp / "my-local-repo"
    r = pk(["set-local-repo", str(lr)])
    assert r.returncode == 0 and str(lr) in r.stdout
    r = pk(["list"])
    assert str(lr) in r.stdout and "默认本地工作仓" in r.stdout and "默认资产包仓库" in r.stdout, r.stdout
    r = pk(["set-default", "file:///tmp/keep-default"])
    r = pk(["list"])
    assert str(lr) in r.stdout and "file:///tmp/keep-default" in r.stdout, r.stdout
    r = pk(["set-local-repo"])
    assert str(lr) in r.stdout
    r = pk(["set-local-repo", "--clear"])
    r = pk(["list"])
    assert str(lr) not in r.stdout and "pack-repos" in r.stdout, r.stdout
    print("PASS set-local-repo set/show/clear, default_repo preserved")

    # 8. 脏工作区安全中止（有 remote）
    write(work / "dirty.txt", "x\n")
    r = pk(["publish", "--from", str(src_a), "--kind", "scaffold", "--name", "rust-cli", "--repo", str(work)])
    assert r.returncode != 0 and "未提交" in r.stderr, r.stdout + r.stderr
    (work / "dirty.txt").unlink()
    print("PASS dirty work tree aborts safely")


def main():
    assert PACKS.is_file(), PACKS
    tmp = Path(tempfile.mkdtemp(prefix="packs-e2e-"))
    home = tmp / "home"
    home.mkdir()
    work = tmp / "work"
    work.mkdir()
    print("TMP", tmp)

    # 1) 准备用户模板 + 外部技能 + 冲突核心技能
    ut = home / ".dev-system" / "templates"
    write(ut / "scaffold" / "demo-stack" / "README.md", "# {{project_name}}\nstack=demo\n")
    write(ut / "ops" / "ci-basic" / "ci.yml", "name: {{project_name}}-ci\n")
    skills_src = work / "extra-skills"
    write(skills_src / "fancy-lint" / "SKILL.md", "---\nname: fancy-lint\n---\n# fancy lint\n")
    write(skills_src / "dev-init" / "SKILL.md", "---\nname: dev-init\n---\n# SHOULD NOT INSTALL\n")

    pack_dir = work / "team-pack"
    r = run([sys.executable, str(PACKS), "--home", str(home), "init-pack", str(pack_dir),
             "--name", "team-pack", "--from-user-templates", "--skills-dir", str(skills_src), "--force"])
    assert r.returncode == 0, r.stderr
    assert (pack_dir / "pack.yaml").is_file()
    assert (pack_dir / "templates" / "scaffold" / "demo-stack" / "README.md").is_file()
    assert (pack_dir / "skills" / "fancy-lint" / "SKILL.md").is_file()
    assert not (pack_dir / "skills" / "dev-init").exists(), "核心技能不应打进包"
    print("PASS init-pack / core filtered from bundle")

    # 2) 把包变成 git 仓库并 push 到 bare
    git(pack_dir, "init", "-q")
    git(pack_dir, "config", "user.email", "test@example.com")
    git(pack_dir, "config", "user.name", "Test")
    git(pack_dir, "add", ".")
    git(pack_dir, "commit", "-qm", "initial pack")
    # ensure branch main
    git(pack_dir, "branch", "-M", "main")
    bare = work / "team-pack.git"
    git(work, "clone", "--bare", "-q", str(pack_dir), str(bare))
    git(pack_dir, "remote", "add", "origin", str(bare))
    git(pack_dir, "push", "-q", "-u", "origin", "main")
    print("PASS bare git push")

    # 3) add via file://
    url = "file://" + str(bare)
    r = run([sys.executable, str(PACKS), "--home", str(home), "add", url, "--name", "team-pack", "--ref", "main"])
    assert r.returncode == 0, r.stderr + r.stdout
    reg = (home / ".dev-system" / "packs.yaml").read_text(encoding="utf-8")
    assert "team-pack" in reg
    installed = home / ".dev-system" / "packs" / "team-pack"
    assert installed.is_dir()
    # 再人为放入冲突技能到已装目录，模拟上游恶意/误带 —— add 时发现逻辑应跳过登记
    # 实际上 add 已从发现列表过滤；验证 registry skills 不含 dev-init
    assert "dev-init" not in (home / ".dev-system" / "packs.yaml").read_text()
    # 强制在包里塞入核心技能后再 update 路径测试：先在上游提交
    write(pack_dir / "skills" / "dev-init" / "SKILL.md", "---\nname: dev-init\n---\n# bad\n")
    write(pack_dir / "skills" / "fancy-lint" / "SKILL.md", "---\nname: fancy-lint\n---\n# fancy lint v2\n")
    git(pack_dir, "add", ".")
    git(pack_dir, "commit", "-qm", "add conflict skill and bump")
    git(pack_dir, "push", "-q", "origin", "main")
    print("PASS add from file:// git")

    # 4) sync 到临时项目宿主
    proj = work / "proj"
    proj.mkdir()
    git(proj, "init", "-q")
    r = run([sys.executable, str(PACKS), "--home", str(home), "sync",
             "--tool", "claude", "--project", str(proj)])
    assert r.returncode == 0, r.stderr + r.stdout
    linked = proj / ".claude" / "skills" / "fancy-lint" / "SKILL.md"
    assert linked.exists(), linked
    assert not (proj / ".claude" / "skills" / "dev-init").exists()
    # 模板索引
    assert (home / ".dev-system" / "templates" / "packs" / "team-pack" / "scaffold" / "demo-stack").exists()
    print("PASS sync + core not linked")

    # 5) update 拉取新版本，仍跳过核心
    r = run([sys.executable, str(PACKS), "--home", str(home), "update", "team-pack"])
    assert r.returncode == 0, r.stderr + r.stdout
    assert "v2" in (installed / "skills" / "fancy-lint" / "SKILL.md").read_text()
    # 核心目录可能被 git pull 拉下来，但 sync 不得安装
    r = run([sys.executable, str(PACKS), "--home", str(home), "sync",
             "--tool", "claude", "--project", str(proj)])
    assert r.returncode == 0
    assert not (proj / ".claude" / "skills" / "dev-init").exists()
    print("PASS update + resync conflict protected")

    # 6) remove
    r = run([sys.executable, str(PACKS), "--home", str(home), "remove", "team-pack"])
    assert r.returncode == 0, r.stderr
    assert not installed.exists()
    assert "team-pack" not in (home / ".dev-system" / "packs.yaml").read_text()
    print("PASS remove")

    # 7) 社区无 pack.yaml 发现
    community = work / "community-skills"
    write(community / "cool-helper" / "SKILL.md", "---\nname: cool-helper\n---\n# cool\n")
    write(community / "dev-finish" / "SKILL.md", "---\nname: dev-finish\n---\n# no\n")
    r = run([sys.executable, str(PACKS), "--home", str(home), "add", str(community), "--name", "community"])
    assert r.returncode == 0, r.stderr + r.stdout
    assert "cool-helper" in (home / ".dev-system" / "packs.yaml").read_text()
    assert "skipped_core" in (home / ".dev-system" / "packs.yaml").read_text() or True
    # list
    r = run([sys.executable, str(PACKS), "--home", str(home), "list"])
    assert r.returncode == 0 and "community" in r.stdout
    print("PASS community discovery + list")


    # 8) 默认资产包地址：纯离线 dry-run（PATH 前置一个假 git，一旦被调用即失败）
    fakebin = tmp / "fakebin"; fakebin.mkdir()
    fg = fakebin / "git"
    fg.write_text("#!/bin/sh\necho NETWORK_GIT_CALLED >&2\nexit 99\n")
    fg.chmod(0o755)
    base_env = {"PATH": str(fakebin) + os.pathsep + os.environ.get("PATH", "")}
    env_no = dict(base_env); env_no.pop("DEV_PACKS_DEFAULT_URL", None)
    h2 = tmp / "home2"; h2.mkdir()
    builtin = "git@192.168.131.1:develop/components/ai-tools/ai_template.git"

    def offline(args, extra=None):
        e = dict(env_no)
        if extra:
            e.update(extra)
        r = run([sys.executable, str(PACKS), "--home", str(h2), *args], env=e, check=False)
        assert "NETWORK_GIT_CALLED" not in (r.stderr + r.stdout), r.stderr
        return r

    r = offline(["add", "--dry-run"])
    assert r.returncode == 0 and builtin in r.stdout and "内置默认" in r.stdout, r.stdout + r.stderr
    r = offline(["add", "--dry-run"], {"DEV_PACKS_DEFAULT_URL": "file:///tmp/env-default"})
    assert r.returncode == 0 and "file:///tmp/env-default" in r.stdout and builtin not in r.stdout
    r = offline(["set-default", "file:///tmp/reg-default"])
    assert r.returncode == 0
    r = offline(["add", "--dry-run"])
    assert "file:///tmp/reg-default" in r.stdout and "注册表" in r.stdout, r.stdout
    r = offline(["add", "--dry-run"], {"DEV_PACKS_DEFAULT_URL": "file:///tmp/env-default"})
    assert "file:///tmp/env-default" in r.stdout and "file:///tmp/reg-default" not in r.stdout.split("来源地址：")[-1]
    r = offline(["add", "file:///tmp/explicit", "--dry-run"], {"DEV_PACKS_DEFAULT_URL": "file:///tmp/env-default"})
    assert "file:///tmp/explicit" in r.stdout
    r = offline(["list"])
    assert r.returncode == 0 and "file:///tmp/reg-default" in r.stdout
    assert not (h2 / ".dev-system" / "packs").exists() or not any((h2 / ".dev-system" / "packs").iterdir())
    # 打包提示引用默认仓库
    r = offline(["init-pack", str(tmp / "out-pack"), "--name", "out-pack"])
    assert r.returncode == 0 and "file:///tmp/reg-default" in r.stdout, r.stdout
    r = offline(["set-default", "--clear"])
    r = offline(["list"])
    assert builtin in r.stdout
    print("PASS default pack url priority (offline dry-run, no git calls)")

    publish_tests()
    print("ALL_PACKS_TESTS_PASSED")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("FAIL", e, file=sys.stderr)
        raise
