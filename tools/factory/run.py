"""Keynes factory: take one `ready-for-agent` ticket to a reviewed PR on the fork.

Stages: G0 ticket gate -> plan (Codex, read-only) -> implement + checks (Codex, retry limit)
-> Qodo local review of uncommitted changes -> commit, push, PR -> Qodo PR review + CI
-> fix loop -> verdict from facts -> run record, issue comment, label.

Manual entry: python3 tools/factory/run.py --issue N [--dry]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import traceback
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent  # noqa: E402
import checks  # noqa: E402
import perf  # noqa: E402
import qodo  # noqa: E402
import work  # noqa: E402
from common import Events, lane_lock, legacy_lane_gate, load_config  # noqa: E402
from github import GitHub, PublicationPending  # noqa: E402
from ticket import criteria, gate  # noqa: E402
from verdict import Facts, judge, unknown_findings  # noqa: E402


def demote(text: str) -> str:
    """Agent text quoted in the PR body, with `## ` headings turned into `### `, so a plan that repeats
    `## Performance claim` cannot end or duplicate a section the factory reads back."""
    return re.sub(r"(?m)^##(?=\s)", "###", text)


NETWORK_FAILURE = re.compile(
    r"tls handshake timeout|i/o timeout|connection (?:timed out|reset|refused)|"
    r"operation timed out|could not resolve host|temporary failure in name resolution|"
    r"network is unreachable|unexpected eof|error connecting to \S+|"
    r"failed to connect to \S+|could(?: not|n't) connect to server|"
    r"context deadline exceeded|http(?:/[\d.]+| error| status| status code)?[ :]+50[234]\b",
    re.IGNORECASE,
)

# Saved checkpoints are retried at most this many times and kept at most this long
# before the factory hands the ticket to a person and deletes the checkpoint.
RESUME_RETRY_LIMIT = 3
RESUME_MAX_AGE_SECONDS = 6 * 3600


def _checkpoint_created_at(path: Path, data: dict) -> float:
    if "createdAt" in data:
        value = data["createdAt"]
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return float(value)
        return 0.0
    try:
        return path.stat().st_mtime
    except OSError:
        return time.time()


def _checkpoint_attempts(data: dict) -> int:
    if "resumeAttempts" not in data:
        return 0
    value = data["resumeAttempts"]
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return RESUME_RETRY_LIMIT


def checkpoint_expired(path: Path, data: dict, now: float | None = None) -> str | None:
    now = time.time() if now is None else now
    if _checkpoint_attempts(data) >= RESUME_RETRY_LIMIT:
        return f"saved run reached the retry limit ({RESUME_RETRY_LIMIT})"
    if (now - _checkpoint_created_at(path, data)) >= RESUME_MAX_AGE_SECONDS:
        hours = RESUME_MAX_AGE_SECONDS // 3600
        return f"saved run exceeded the {hours}h age limit"
    return None


class Run:
    def __init__(self, cfg: dict, number: int, dry: bool) -> None:
        self.cfg, self.number, self.dry = cfg, number, dry
        self.gh = GitHub(cfg["repo"])
        self.ev = Events()
        self.facts = Facts(review_round_limit=cfg["limits"]["prReviewRounds"])
        self.accepted: set[str] = set()   # finding ids the agent disputed and the factory settled its way
        self.stamp = time.strftime("%Y%m%d-%H%M%S")
        home = Path(cfg["home"])
        self.home = home
        self.workdir = str(home / "work")
        self.candidate = checks.Candidate(cfg, self.workdir, self.facts)
        self.logs = home / "logs" / f"{number}-{self.stamp}"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.branch = f"{cfg['issueBranchPrefix']}{number}"
        self.pr: dict | None = None
        self.remove_trigger = False
        self.record: dict = {"issue": number, "started": self.stamp, "branch": self.branch}
        self.resume_path = home / "resume" / f"{number}.json"
        self.resume_data: dict | None = None
        self.resume_created_at: float | None = None
        self.resume_attempts = 0
        self.is_resuming = False
        self.retry_error: str | None = None
        self.replaying_finish = False
        self.reviewed_sets: set[tuple[str, ...]] = set()
        self.native_libraries: dict[str, str | None] = {}

    # ---- helpers -------------------------------------------------------------------------
    def path(self, name: str) -> str:
        return str(self.logs / name)

    def record_path(self) -> Path:
        runs = self.home / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        return runs / f"{self.number}-{self.stamp}.json"

    def write_record(self) -> Path:
        out = self.record_path()
        out.write_text(json.dumps(self.record, indent=2, ensure_ascii=False), encoding="utf-8")
        return out

    def _write_resume(self, data: dict) -> None:
        self.resume_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.resume_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.resume_path)
        self.resume_data = data

    def save_resume(self, phase: str, **publication) -> None:
        if self.resume_created_at is None:
            self.resume_created_at = time.time()
        if phase == "finish" and self.resume_data and "handoffNotified" not in publication and self.resume_data.get("handoffNotified"):
            publication["handoffNotified"] = True
        data = {
            "repo": self.cfg["repo"], "issue": self.number, "branch": self.branch, "phase": phase,
            "base": self.record.get("base"), "extraChecks": self.record.get("extraChecks"),
            "facts": asdict(self.facts), "pr": self.pr["number"] if self.pr else None,
            "reviewed": sorted(self.reviewed_sets), "nativeLibraries": self.native_libraries,
            "createdAt": self.resume_created_at, "resumeAttempts": self.resume_attempts,
            "yieldToOther": False, **publication,
        }
        self._write_resume(data)

    def resume_limit_reason(self) -> str | None:
        if self.resume_data is None:
            return None
        if self.resume_attempts >= RESUME_RETRY_LIMIT:
            return f"saved run reached the retry limit ({RESUME_RETRY_LIMIT})"
        if self.resume_created_at is not None and (time.time() - self.resume_created_at) >= RESUME_MAX_AGE_SECONDS:
            hours = RESUME_MAX_AGE_SECONDS // 3600
            return f"saved run exceeded the {hours}h age limit"
        return None

    def can_defer(self) -> bool:
        return self.resume_data is not None and self.resume_limit_reason() is None

    def exhaustion_reason(self, error: str | None = None) -> str:
        reason = self.resume_limit_reason() or "saved run could not be retried"
        return f"{reason}: {error}" if error else reason

    def defer(self, error: str) -> None:
        self.retry_error = error
        if self.resume_data is not None:
            if self.resume_created_at is None:
                self.resume_created_at = time.time()
            self._write_resume({
                **self.resume_data,
                "createdAt": self.resume_created_at,
                "resumeAttempts": self.resume_attempts,
                "yieldToOther": self.is_resuming,
                "lastError": error[-500:],
            })
        self.ev.add("resume-pending", issue=self.number, head=self.facts.head,
                    attempts=self.resume_attempts, error=error)

    def resume(self, issue: dict, data: dict) -> bool:
        self.resume_data = data
        self.is_resuming = True
        self.resume_created_at = _checkpoint_created_at(self.resume_path, data)
        expired_before = checkpoint_expired(self.resume_path, data)
        self.resume_attempts = _checkpoint_attempts(data) + 1
        if (data["repo"], data["issue"], data["branch"]) != (self.cfg["repo"], self.number, self.branch):
            raise RuntimeError("the saved factory run belongs to a different issue or repository")
        self.facts = Facts(**data["facts"])
        head = self.facts.head
        phase = data["phase"]
        if not head or self.facts.checks_sha != head or phase not in {"publish", "review", "finish"}:
            raise RuntimeError("the saved factory run has no matching checked commit")
        self.base = data["base"]
        self.record.update(base=self.base, extraChecks=data["extraChecks"])
        self.accepted = {entry.split(": ", 1)[0] for entry in self.facts.accepted_disputes}
        self.reviewed_sets = {tuple(ids) for ids in data["reviewed"]}
        self.native_libraries = data.get("nativeLibraries", {})
        pr = (self.gh.publication_pr(self.branch, self.cfg["base"], data["pr"])
              if phase != "finish" or data["pr"] else None)
        previous = data.get("previous")
        if pr and pr["headRefOid"] not in (head, previous):
            raise RuntimeError("the PR head changed outside the factory")
        if not pr and phase == "review":
            raise RuntimeError("the previously published PR could not be found")
        labels = self.cfg["labels"]
        blocking_labels = set(self.cfg["skipLabels"])
        if phase != "finish":
            blocking_labels.add(labels["help"])
        current_labels = set(issue["labels"]) | set((pr or {}).get("labels", []))
        stopping = sorted(current_labels.intersection(blocking_labels))
        if stopping:
            if pr:
                self.record["pr"] = pr["url"]
            reason = f"resume stopped by label(s): {', '.join(stopping)}"
            self.ev.add("resume-stopped", issue=self.number, phase=phase, labels=stopping, reason=reason)
            label_error = None if self.dry else self.gh.relabel(self.number, [], [labels["working"]])
            if label_error and self.can_defer() and NETWORK_FAILURE.search(label_error):
                self.defer(label_error)
            else:
                self.resume_path.unlink(missing_ok=True)
            self.record.update({
                "finished": time.strftime("%Y%m%d-%H%M%S"),
                "outcome": "resume-stopped",
                "reason": reason,
                "stoppingLabels": stopping,
                "facts": asdict(self.facts),
                "events": self.ev.items,
                "githubErrors": self.gh.errors,
            })
            out = self.write_record()
            print(f"resume stopped ({', '.join(stopping)}): {out}")
            return False
        self.pr = pr
        if pr:
            self.record["pr"] = pr["url"]
        if expired_before:
            last_error = data.get("lastError")
            self.facts.stopped_by = f"{expired_before} (last error: {last_error})" if last_error else expired_before
            self.ev.add("resume-expired", issue=self.number, phase=phase, reason=self.facts.stopped_by)
            return True
        self.ev.add("resume", phase=phase, issue=self.number, head=head, pr=self.record.get("pr"))
        if phase == "finish":
            self.replaying_finish = True
            return True

        self.candidate = checks.Candidate(self.cfg, self.workdir, self.facts)
        supplied_extra = data["extraChecks"]["run"]
        extra, rejected, duplicate = checks.extra_checks(supplied_extra, self.cfg["checks"]["extraCheckPattern"],
                                                         checks.already_run(self.cfg))
        if rejected or duplicate or extra != supplied_extra:
            raise RuntimeError("saved checks no longer match the factory's allowlist")
        runner_dir = str(Path(__file__).resolve().parents[2])
        work.ensure(runner_dir, self.workdir, f"{self.cfg['remote']}/{self.cfg['base']}")
        if work.dirty(self.workdir):
            raise RuntimeError("the Issue worktree has uncommitted changes")
        if work.head(self.workdir) != head or work.git(self.workdir, "rev-parse", "--abbrev-ref", "HEAD") != self.branch:
            if work.git(self.workdir, "rev-parse", "--verify", f"refs/heads/{self.branch}") != head:
                raise RuntimeError("the local issue branch head changed outside the saved run")
            work.checkout(self.workdir, head, branch=self.branch)
        if work.head(self.workdir) != head:
            raise RuntimeError("the Issue worktree does not have the checked commit")
        self.restore_native_libraries()
        if not pr or pr["headRefOid"] == previous:
            ref = f"refs/heads/{self.branch}"
            remote = work.git(self.workdir, "ls-remote", "--heads", self.cfg["remote"], ref)
            if remote != f"{head}\t{ref}":
                if remote != (f"{previous}\t{ref}" if previous else ""):
                    raise RuntimeError("the remote issue branch head changed outside the factory")
                work.push(self.workdir, self.cfg["remote"], self.branch, expected_head=previous or "")
        if not pr:
            pr = self.gh.create_pr(self.branch, self.cfg["base"], data["title"], data["body"])
        elif pr["headRefOid"] == previous:
            pr = self.gh.publication_pr(self.branch, self.cfg["base"], pr["number"])
            if pr["headRefOid"] == previous:
                raise PublicationPending("the pushed review fix is not visible on the PR yet")
        if not pr or pr["headRefOid"] != head:
            raise RuntimeError("the PR head could not be verified after publication")
        self.pr = pr
        self.record["pr"] = pr["url"]
        self.save_resume("review")
        self.pr_loop(issue, extra, self.facts.base_failures)
        return True

    def restore_native_libraries(self) -> None:
        if not self.facts.native_changed:
            return
        libraries = self.cfg["checks"]["nativeBuildOutputs"]
        found = {path: checks.file_digest(Path(self.workdir) / path) for path in libraries}
        if all(found.values()) and found == self.native_libraries:
            return
        results: list[dict] = []
        runner = checks.Runner(self.cfg, self.workdir, self.path("checks-resume-native"))
        ok = runner.run_native(results)
        self.ev.add("resume-native", results=results)
        if not ok or checks.failed(results):
            raise RuntimeError("could not restore the verified macOS libraries for the checked commit")
        self.native_libraries = results[0]["libraries"]

    def stop_with_patch(self, reason: str, base: str) -> None:
        patches = work.save_patch(self.workdir, base, self.logs / "fix.patch")
        self.facts.stopped_by = f"{reason}\n\n{work.patch_notice(patches)}"

    def stop_failed_agent(self, out: dict, stage: str, base: str) -> None:
        reason = f"{agent.failure_reason(out)} during {stage}"
        self.ev.add("agent", stage=stage, ok=False, code=out["code"], reason=reason)
        self.stop_with_patch(reason, base)

    def run_checks(self, label: str, extra: list[str], base_failed: list[str]) -> tuple[list[dict], list[str]]:
        base = self.facts.head or self.base
        files = work.changed(self.workdir, base)
        res, after = self.candidate.run(base, files, self.path(f"checks-{label}"), extra)
        # AGENTS.md: found failures are fixed before a push, including ones master already had.
        # A plan-requested check that already fails on the base says nothing about this change, so
        # it does not hold the work up. The default checks keep the rule above.
        new = [n for n in checks.failed(res) if n not in self.facts.base_extra_failures]
        self.ev.add("checks", label=label, failed=checks.failed(res), new=new, results=res)
        _, self.facts.human_paths, _ = self.candidate.scope(after)
        return res, new

    def scope_problems(self, files: list[str] | None = None) -> list[str]:
        if files is None:
            files = work.changed(self.workdir, self.facts.head or self.base)
        bad, self.facts.human_paths, _ = self.candidate.scope(files)
        return [f"files outside the agent's area changed: {', '.join(bad)}. Revert them."] if bad else []

    def commit_checked(self, message: str) -> bool:
        files = work.changed(self.workdir, self.facts.head or self.base)
        problems = self.scope_problems(files)
        if problems:
            self.facts.stopped_by = problems[0]
        if problems or self.facts.human_paths:
            return False
        _, _, native = work.scope(self.cfg, files)
        problem = self.candidate.commit_problem(native)
        if problem:
            self.facts.stopped_by = problem
            return False
        if not files:
            self.facts.stopped_by = "no changes remain after the checks"
            return False
        self.facts.head = self.facts.checks_sha = work.commit(self.workdir, message)
        if self.candidate.built:
            self.native_libraries = dict(self.candidate.built)
        self.candidate.committed()
        return True

    # ---- stages --------------------------------------------------------------------------
    def plan(self, issue: dict) -> str | None:
        prompt = agent.render("plan", number=str(self.number), title=issue["title"], body=issue["body"] or "")
        out = agent.codex(self.cfg, self.workdir, prompt, self.path("plan.md"), writable=False)
        plan = out["report"]
        missing = agent.plan_complete(plan)
        self.ev.add("plan", ok=out["ok"], missing=missing)
        if not out["ok"] or missing:
            self.facts.stopped_by = f"the plan step failed (exit {out['code']}, missing {missing})"
            return None
        self.facts.plan_questions = agent.plan_questions(plan)
        self.gh.comment(self.number, f"### Factory plan (Codex, read-only)\n\n{plan}")
        return plan

    def implement(self, issue: dict, plan: str, extra: list[str], base_failed: list[str]) -> bool:
        feedback, new = "", []
        crit = "\n".join(f"- {c}" for c in criteria(issue["body"]))
        for attempt in range(1, self.cfg["limits"]["implementAttempts"] + 1):
            prompt = agent.render("implement", number=str(self.number), title=issue["title"],
                                  body=issue["body"] or "", criteria=crit, plan=plan,
                                  feedback=f"Problems from the previous attempt:\n\n{feedback}" if feedback else "")
            out = agent.codex(self.cfg, self.workdir, prompt, self.path(f"implement-{attempt}.md"), writable=True)
            self.record.setdefault("reports", []).append(out["report"][-4000:])
            if not out["ok"]:
                self.stop_failed_agent(out, f"implementation attempt {attempt}", self.base)
                return False
            question = (work.scratch(self.workdir, "question.md") or "").strip()
            if question:
                self.facts.stopped_by = f"the agent asks: {question[:1500]}"
                return False
            if work.head(self.workdir) != self.base:
                self.facts.stopped_by = "the agent made its own commits"
                return False
            if not work.changed(self.workdir, self.base):
                feedback = "You changed no files."
                self.ev.add("implement", attempt=attempt, result="no changes")
                continue
            problems = self.scope_problems()
            if self.facts.human_paths:
                return False
            if problems:
                feedback = "\n".join(problems)
                self.ev.add("implement", attempt=attempt, result="scope", problems=problems)
                continue
            res, new = self.run_checks(f"implement-{attempt}", extra, base_failed)
            if self.facts.human_paths:
                return False
            if not new:
                self.ev.add("implement", attempt=attempt, result="checks pass")
                return True
            feedback = checks.feedback(res, new)
            old = [n for n in new if n in base_failed]
            if old:
                feedback += ("\n\nThese also failed on master before your change. AGENTS.md requires "
                             "fixing found failures before a push, so they are yours too: " + ", ".join(old))
        self.facts.stopped_by = f"checks still fail after {self.cfg['limits']['implementAttempts']} attempts"
        if new:
            self.facts.stopped_by += ": " + ", ".join(new)
        self.facts.new_failures = new
        return False

    def local_review(self, issue: dict, plan: str, extra: list[str], base_failed: list[str]) -> bool:
        seen: set[tuple] = set()
        recent = ["Initial implementation of the ticket by Codex."]
        for rnd in range(1, self.cfg["limits"]["localReviewRounds"] + 1):
            ctx = {
                "decisions": [f"Ticket #{self.number} scope as written by its author; plan from a Codex read-only pass."],
                "notes": f"Ticket: {issue['title']}\n\n{issue['body']}\n\nPlan:\n{plan[:12000]}",
                "recent_work": recent,
            }
            ctx_file = self.path(f"review-context-{rnd}.json")
            Path(ctx_file).write_text(json.dumps(ctx, ensure_ascii=False), encoding="utf-8")
            rev = qodo.local_review(self.cfg["tools"]["qodo"], self.workdir, self.cfg["repo"], self.base, ctx_file,
                                    self.cfg["limits"]["localReviewTimeoutMinutes"])
            self.record.setdefault("localReviews", []).append(
                {k: rev.get(k) for k in ("ok", "complete", "error", "comment")}
                | {level: [b.get("id") for b in rev.get(level, [])]
                   for level in ("blocking", "informational", "unknown")})
            self.ev.add("local-review", round=rnd, ok=rev["ok"], complete=rev.get("complete"),
                        blocking=len(rev.get("blocking", [])))
            if not rev["ok"]:
                if self.cfg["limits"].get("localReviewRequired", True):
                    self.facts.stopped_by = f"Qodo local review failed: {rev['error']}"
                    return False
                # Best effort: the PR review at head is still required by verdict.py.
                self.record["localReviewSkipped"] = rev["error"]
                self.ev.add("local-review", round=rnd, skipped=True)
                return True
            if not rev["complete"]:
                self.facts.local_review_incomplete = True
            if rev.get("unknown"):
                ids = ", ".join(f"{b.get('id')} ({b.get('action_level')!r})" for b in rev["unknown"])
                self.facts.stopped_by = f"local Qodo findings with an unknown action_level: {ids}"
                return False
            if not rev["complete"] and self.cfg["limits"].get("localReviewRequired", True):
                self.facts.stopped_by = "the required Qodo local review was incomplete"
                return False
            # Findings the agent disputed are settled: its judgement wins over Qodo's.
            open_blocking = [b for b in rev["blocking"] if str(b.get("id")) not in self.accepted]
            ids = tuple(sorted(str(b.get("id")) for b in open_blocking))
            if not ids:
                return True
            if ids in seen:
                break
            seen.add(ids)
            if rnd == self.cfg["limits"]["localReviewRounds"]:
                break
            if not self.fix(issue, open_blocking, "local review of uncommitted changes", False, extra, base_failed):
                return False
            recent = [f"Addressed local-review findings {', '.join(ids)}; fixes only."]
        self.facts.local_blocking = list(ids)
        return True

    def fix(self, issue: dict, findings: list[dict], source: str, committed: bool,
            extra: list[str], base_failed: list[str]) -> bool:
        prompt = agent.render("fix-review", number=str(self.number), title=issue["title"],
                              committed=" and committed" if committed else "",
                              source=source, findings=qodo.describe(findings))
        out = agent.codex(self.cfg, self.workdir, prompt, self.path(f"fix-{int(time.time())}.md"), writable=True)
        self.record.setdefault("reports", []).append(out["report"][-4000:])
        base = self.facts.head or self.base
        if not out["ok"]:
            self.stop_failed_agent(out, source, base)
            return False
        try:
            disputes = agent.parse_disputes(work.scratch(self.workdir, "disagree.md"), findings)
        except ValueError as e:
            self.stop_with_patch(str(e), base)
            return False
        self.accept_disputes(disputes, findings, committed)
        if work.head(self.workdir) != base:
            self.facts.stopped_by = "the agent made its own commits"
            return False
        problems = self.scope_problems()
        if problems:
            self.facts.stopped_by = problems[0]
        if problems or self.facts.human_paths:
            return False
        res, new = self.run_checks(f"fix-{time.time_ns()}", extra, base_failed)
        rounds = self.cfg["limits"].get("checkFixRounds", 0)
        session = out.get("session")
        for attempt in range(1, rounds + 1):
            if not new or self.facts.human_paths:
                break
            # Same repair loop as the PR watcher: hand Codex the failing checks in the fixing conversation.
            prompt = agent.render("fix-checks", number=str(self.number), title=issue["title"],
                                  feedback=checks.feedback(res, new))
            out = agent.codex(self.cfg, self.workdir, prompt, self.path(f"fix-checks-{attempt}-{int(time.time())}.md"),
                              writable=True, session=session)
            session = out.get("session") or session
            self.record.setdefault("reports", []).append(out["report"][-4000:])
            if not out["ok"]:
                self.stop_failed_agent(out, f"check-fix round {attempt} after {source}", base)
                return False
            if work.head(self.workdir) != base:
                self.facts.stopped_by = "the agent made its own commits"
                return False
            problems = self.scope_problems()
            if problems:
                self.facts.stopped_by = problems[0]
            if problems or self.facts.human_paths:
                return False
            res, new = self.run_checks(f"fix-checks-{attempt}-{time.time_ns()}", extra, base_failed)
        self.facts.new_failures = new
        if new:
            tried = f" and {rounds} check-fix round{'s' if rounds != 1 else ''}" if rounds else ""
            self.facts.stopped_by = f"checks fail after the review fix{tried}: " + ", ".join(new)
            return False
        return not self.facts.human_paths

    def accept_disputes(self, disputes: list[tuple[str, str]], findings: list[dict], committed: bool) -> None:
        """Settle disputed Medium findings automatically; High and unknown-level disputes always go to a person."""
        by_id = {str(f.get("id")): f for f in findings if isinstance(f, dict) and f.get("id") is not None}
        for finding_id, evidence in disputes:
            entry = f"{finding_id}: {evidence}"
            finding = by_id.get(finding_id)
            if not qodo.dispute_dismiss_allowed(finding, self.cfg):
                if self.cfg.get("acceptAgentDisputes", True) is True and (finding or {}).get("action_level") == "action_required":
                    self.facts.disagreements.append(f"{entry} (High/action_required requires human review)")
                else:
                    self.facts.disagreements.append(entry)
                continue
            error = qodo.dismiss(self.cfg["tools"]["qodo"], finding_id,
                                 qodo.accepted_explanation(evidence)) if committed else None
            if error:
                self.record.setdefault("dismissErrors", {})[finding_id] = error
                self.facts.disagreements.append(f"{entry} (dismissing it in Qodo failed: {error[:200]})")
                continue
            self.accepted.add(finding_id)
            self.facts.accepted_disputes.append(entry)

    def pr_body(self, issue: dict, plan: str) -> str:
        crit = "\n".join(f"- [ ] {c}" for c in criteria(issue["body"]))
        reports = self.record.get("reports") or [""]
        skipped = self.record.get("localReviewSkipped")
        local = (f"Qodo local review did not run: {skipped[:400]}\n\n" if skipped else "")
        if self.facts.accepted_disputes:
            local += ("Findings the agent disputed, settled its way (its judgement takes precedence):\n"
                      + "\n".join(f"- {demote(d[:800])}" for d in self.facts.accepted_disputes) + "\n\n")
        if self.facts.base_extra_failures:
            local += ("Plan-requested checks that already fail on the base and were not held against this change:\n"
                      + "\n".join(f"- `{n}`" for n in self.facts.base_extra_failures) + "\n\n")
        if self.facts.local_review_incomplete:
            local += "Qodo local review coverage was incomplete. See the factory run record for details.\n\n"
        # The PR poller runs the performance check before merging a PR that carries this section.
        claim = perf.parse_claim_section(issue["body"] or "")
        claimed = perf.claim_text(*claim) + "\n" if claim else ""
        # The notes get their own heading so the claim section above ends where it should.
        local = f"## Local review notes\n{local}" if local else ""
        return (f"Closes #{self.number}\n\n## Acceptance criteria\n{crit}\n\n{claimed}{local}"
                f"## Factory\nPlan, checks and reviews are in the run record `{self.stamp}` "
                f"and the issue comments. The verdict is computed from facts, not from this report.\n\n"
                f"{self.facts.report()}\n\n"
                f"<details><summary>Plan</summary>\n\n{demote(plan[:20000])}\n\n</details>\n\n"
                f"<details><summary>Agent report</summary>\n\n{demote(reports[-1][:12000])}\n\n</details>\n\n"
                f"Implemented-By: Codex ({self.cfg['agent']['model']})\n")

    def pr_loop(self, issue: dict, extra: list[str], base_failed: list[str]) -> None:
        lim = self.cfg["limits"]
        while True:
            head = self.facts.head
            rev = qodo.wait_pr_review(self.cfg["tools"]["qodo"], self.pr["url"], head, lim["prReviewTimeoutMinutes"])
            if rev.get("timed_out") and rev.get("read_failed"):
                error = "Qodo PR review read failed through the review timeout"
                self.ev.add("pr-review", round=self.facts.review_rounds, status="read_failed", error=error)
                if self.can_defer():
                    self.defer(error)
                    return
                if self.resume_data:
                    self.facts.stopped_by = self.exhaustion_reason(error)
                    return
            session = rev.get("review_session") or {}
            self.facts.review_status = session.get("status") if session.get("commit_sha") == head else (
                "not started on the head" if not rev.get("timed_out") else "timed out")
            self.facts.review_sha = session.get("commit_sha")
            self.facts.review_complete = session.get("review_complete") if session.get("commit_sha") == head else None
            self.facts.findings = rev.get("findings") or []
            self.facts.ci_state = self.wait_ci(head, lim["ciTimeoutMinutes"])
            if self.can_defer() and self.facts.ci_state == "error" and self.gh.errors:
                if NETWORK_FAILURE.search(self.gh.errors[-1]):
                    self.defer(self.gh.errors[-1])
                    return
            block = qodo.blocking(self.facts.findings)
            self.ev.add("pr-review", round=self.facts.review_rounds, status=self.facts.review_status,
                        blocking=len(block), ci=self.facts.ci_state)
            if self.facts.ci_state == "error" or self.facts.review_status != "completed" or not block:
                return
            if unknown_findings(self.facts.findings):
                return
            if self.facts.review_rounds >= lim["prReviewRounds"]:
                return
            ids = tuple(sorted(str(f.get("id")) for f in block))
            if ids in self.reviewed_sets:
                self.facts.review_stalled = True
                return
            self.reviewed_sets.add(ids)
            self.facts.review_rounds += 1
            if not self.fix(issue, block, f"PR review of {head[:10]}", True, extra, base_failed):
                return
            if not work.dirty(self.workdir):
                if set(ids) <= self.accepted:
                    # Every finding was disputed and dismissed in Qodo; re-read so the verdict sees them closed.
                    self.facts.findings = (qodo.pr_review(self.cfg["tools"]["qodo"], self.pr["url"]) or {}).get(
                        "findings") or self.facts.findings
                    return
                self.facts.review_stalled = True
                return
            if not self.commit_checked(f"Issue #{self.number}: address Qodo findings {', '.join(ids)}\n\n"
                                       f"Implemented-By: Codex ({self.cfg['agent']['model']})\n"):
                return
            self.save_resume("publish", previous=head)
            work.push(self.workdir, self.cfg["remote"], self.branch, expected_head=head)
            self.save_resume("review")
            self.gh.comment(self.pr["number"], f"Factory checks for `{self.facts.head}`\n\n{self.facts.report()}",
                            pull_request=True)
            if self.facts.disagreements:
                return

    def wait_ci(self, sha: str, timeout_min: int) -> str | None:
        deadline = time.time() + timeout_min * 60
        state = None
        while time.time() < deadline:
            state = self.gh.ci_state(sha)
            if state in ("success", "failure", "error"):
                return state
            time.sleep(60)
        return state

    # ---- main ----------------------------------------------------------------------------
    def go(self, issue: dict) -> None:
        cfg = self.cfg
        L = cfg["labels"]
        errors = gate(issue["title"], issue["body"] or "", issue["labels"], cfg["skipLabels"])
        self.ev.add("G0", errors=errors)
        if errors:
            self.facts.stopped_by = "the ticket is not ready: " + "; ".join(errors)
            self.remove_trigger = L["trigger"] in issue["labels"]
            return
        if self.dry:
            self.ev.add("dry", note="G0 passed; stopping before any write")
            return
        err = self.gh.relabel(self.number, [L["working"]], [L["trigger"]])
        if err:
            raise RuntimeError(err)
        existing = self.gh.open_pr(self.branch)
        if existing:
            self.facts.stopped_by = f"an open PR already exists for {self.branch}: {existing['url']}"
            return
        runner_dir = str(Path(__file__).resolve().parents[2])
        work.ensure(runner_dir, self.workdir, f"{cfg['remote']}/{cfg['base']}")
        self.base = work.prepare(self.workdir, cfg["remote"], cfg["base"], self.branch)
        self.record["base"] = self.base
        self.ev.add("worktree", base=self.base)

        base_res = checks.base_results(cfg, self.workdir, self.base, str(self.home / "base-checks"),
                                       self.path("checks-base"))
        base_failed = checks.failed(base_res)
        self.facts.base_failures = base_failed
        self.ev.add("base-checks", failed=base_failed)

        plan = self.plan(issue)
        if plan is None or self.facts.plan_questions:
            return
        extra, rejected, dup = checks.extra_checks(agent.plan_checks(plan), cfg["checks"]["extraCheckPattern"],
                                                   checks.already_run(cfg))
        self.record["extraChecks"] = {"run": extra, "rejected": rejected, "alreadyRun": dup}
        if extra and not rejected:
            self.facts.base_extra_failures = checks.failed(
                checks.Runner(cfg, self.workdir, self.path("checks-base-extra")).run_extras(extra))
            self.ev.add("base-extra-checks", failed=self.facts.base_extra_failures)
        # It only runs when native sources change; judge() flags the request if they do not.
        self.facts.native_requested = checks.requests_native(dup, cfg)
        self.facts.rejected_checks = rejected
        if rejected:
            return

        if not self.implement(issue, plan, extra, base_failed):
            return
        if not self.local_review(issue, plan, extra, base_failed):
            return

        title = f"Issue #{self.number}: {issue['title']}"
        if not self.commit_checked(f"{title}\n\nImplemented-By: Codex ({cfg['agent']['model']})\n"):
            return
        body = self.pr_body(issue, plan)
        if self.facts.head:
            self.save_resume("publish", title=title, body=body)
        work.push(self.workdir, cfg["remote"], self.branch)
        # The PR poller skips issue branches until finish() adds the hand-off label on READY.
        self.pr = self.gh.create_pr(self.branch, cfg["base"], title, body)
        self.record["pr"] = self.pr["url"]
        if self.facts.head:
            self.save_resume("review")
        self.ev.add("pr", url=self.pr["url"], head=self.facts.head)
        self.pr_loop(issue, extra, base_failed)

    def finish(self) -> int:
        if self.retry_error:
            return 1
        if not self.resume_data and not self.pr and self.facts.head and not self.dry:
            # The PR may exist even if create_pr() raised after `gh pr create`; find it so it gets a label.
            try:
                self.pr = self.gh.open_pr(self.branch)
            except Exception as e:
                self.gh.errors.append(f"look up PR for {self.branch}: {e}")
            if self.pr:
                self.record["pr"] = self.pr["url"]
                self.facts.stopped_by = self.facts.stopped_by or "the PR was opened but the run lost track of it"
        if self.pr:
            try:
                remote = (self.gh.publication_pr(self.branch, self.cfg["base"], self.pr["number"])
                          if self.resume_data else self.gh.open_pr(self.branch))
                remote_head = (remote or {}).get("headRefOid")
                if self.resume_data and remote_head is None:
                    self.facts.stopped_by = self.facts.stopped_by or "the final PR head could not be verified"
                    self.pr = None
                elif remote_head and remote_head != self.facts.head:
                    self.facts.stopped_by = self.facts.stopped_by or "the PR head moved outside the factory"
                    if self.resume_data:
                        self.pr = None
                elif remote and "labels" in remote:
                    self.pr = {**self.pr, "labels": remote["labels"]}
            except Exception as e:
                self.gh.errors.append(f"look up PR for {self.branch}: {e}")
                if self.can_defer() and NETWORK_FAILURE.search(str(e)):
                    if self.resume_data["phase"] != "publish":
                        self.save_resume("finish")
                    self.defer(str(e))
                    return 1
                self.facts.stopped_by = self.facts.stopped_by or (
                    self.exhaustion_reason(str(e)) if self.resume_data and not self.can_defer()
                    else "the final PR head could not be verified"
                )
                if self.resume_data:
                    self.pr = None
        v = judge(self.facts)
        self.record.update({"finished": time.strftime("%Y%m%d-%H%M%S"), "verdict": v.verdict,
                            "reasons": v.reasons, "forHuman": v.for_human, "facts": asdict(self.facts),
                            "events": self.ev.items})
        out = self.record_path()
        L = self.cfg["labels"]
        handoff_failed = False
        if not self.dry:
            if self.resume_data:
                self.save_resume("finish")
            lines = [f"### Factory verdict: **{v.verdict}**", ""] + [f"- {r}" for r in v.reasons]
            if v.for_human:
                lines += ["", "For a person to decide (informational findings):"] + [f"- {x}" for x in v.for_human]
            if self.pr:
                lines += ["", f"PR: {self.pr['url']}"]
            lines += ["", self.facts.report(), "", f"Run record: `{out.name}`"]
            done = v.verdict == "READY"
            if not self.replaying_finish or not done:
                self.gh.comment(self.number, "\n".join(lines))
            remove = [L["working"], L["trigger"]] if self.remove_trigger else [L["working"]]
            label_error = None
            if done and self.pr:
                # Hand the PR to the poller before marking the issue done, so the issue is never
                # marked done while the PR remains invisible to watch_prs.py.
                pr_remove = [L["help"]] if L["help"] in (self.pr.get("labels") or []) else []
                label_error = self.gh.relabel(self.pr["number"], [L["handoff"]], pr_remove)
                if label_error:
                    handoff_failed = True
                    # The poller skips issue branches without the label, so a person must hand it over.
                    self.gh.relabel(self.pr["number"], [L["help"]], [])
                    if not (self.resume_data and self.resume_data.get("handoffNotified")):
                        before_errors = len(self.gh.errors)
                        self.gh.comment(self.pr["number"],
                                        f"### Factory could not hand this PR to the poller\n\n{label_error}\n\n"
                                        f"Add `{L['handoff']}` and remove `{L['help']}` to let the poller review and merge it.",
                                        pull_request=True)
                        if self.resume_data and len(self.gh.errors) == before_errors:
                            self.save_resume("finish", handoffNotified=True)
                    if not self.can_defer():
                        if self.resume_data and self.replaying_finish:
                            self.gh.comment(self.number,
                                            f"### Factory hand-off stopped: **NEEDS_HUMAN**\n\n"
                                            f"- {self.exhaustion_reason(label_error)}\n\n"
                                            f"PR: {self.pr['url']}\n\nRun record: `{out.name}`")
                        self.gh.relabel(self.number, [L["help"]], remove)
                else:
                    label_error = self.gh.relabel(self.number, [L["done"]], remove)
            else:
                label_error = self.gh.relabel(self.number, [L["done"] if done else L["help"]], remove)
                if self.pr and (not self.resume_data or not label_error):
                    label_error = self.gh.relabel(self.pr["number"], [L["help"]], [])
            if self.resume_data:
                if self.can_defer() and (handoff_failed or (label_error and NETWORK_FAILURE.search(label_error))):
                    self.defer(label_error)
                else:
                    self.resume_path.unlink(missing_ok=True)
        self.record["githubErrors"] = self.gh.errors
        self.write_record()
        print(f"verdict {v.verdict}: {out}")
        return 1 if (self.gh.errors or self.retry_error or handoff_failed) else 0


def claimable(tickets: list[dict], cfg: dict) -> list[int]:
    """Open `ready-for-agent` tickets the poller may start, oldest first.

    A ticket that is being worked on or waits for a person is not taken again."""
    L = cfg["labels"]
    held = set(cfg["skipLabels"]) | {L["working"], L["help"]}
    return [t["number"] for t in tickets if L["trigger"] in t["labels"] and not held.intersection(t["labels"])]


def next_ticket(gh: GitHub, cfg: dict) -> int | None:
    for number in claimable(gh.tickets(cfg["labels"]["trigger"]), cfg):
        if not gh.open_pr(f"{cfg['issueBranchPrefix']}{number}"):
            return number
    return None


def saved_checkpoints(resumes: Path) -> list[Path]:
    return sorted((p for p in resumes.glob("*.json") if p.stem.isdecimal()), key=lambda p: int(p.stem))


def _clear_yield(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({**data, "yieldToOther": False}, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def pick_next_issue(resumes: Path, gh: GitHub, cfg: dict) -> int | None:
    """Choose the next issue for `--next`: numeric order for saved checkpoints, yielding after a
    failed retry so one stuck checkpoint cannot starve new tickets."""
    ready: list[int] = []
    yielding: list[tuple[Path, dict]] = []
    for path in saved_checkpoints(resumes):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not data:
                raise ValueError("expected a saved run object")
        except (OSError, ValueError):
            ready.append(int(path.stem))
            continue
        if data.get("yieldToOther") and checkpoint_expired(path, data) is None:
            yielding.append((path, data))
        else:
            ready.append(int(path.stem))
    if ready:
        return ready[0]
    if yielding:
        for path, data in yielding:
            _clear_yield(path, data)
        return next_ticket(gh, cfg) or int(yielding[0][0].stem)
    return next_ticket(gh, cfg)


def process_ticket(a: argparse.Namespace, cfg: dict) -> int:
    gh = GitHub(cfg["repo"])
    resumes = Path(cfg["home"]) / "resume"
    if a.next and not a.issue:
        if not cfg.get("autoClaimIssues", False):
            return 0
        a.issue = next_ticket(gh, cfg) if a.dry else pick_next_issue(resumes, gh, cfg)
        if not a.issue:
            return 0
    if not a.issue:
        print("pass --issue N, or --next to take the oldest claimable ready-for-agent ticket")
        return 2
    issue = gh.issue(a.issue)
    checkpoint = resumes / f"{a.issue}.json"
    if issue.get("state", "OPEN") != "OPEN":
        if not a.dry:
            checkpoint.unlink(missing_ok=True)
        print(f"issue #{a.issue} is {issue['state'].lower()}; nothing to do")
        return 0
    recovering = not a.dry and checkpoint.is_file()
    if not a.dry and not recovering and cfg["labels"]["trigger"] not in issue["labels"]:
        # Claimed by another run (or never queued): starting again would only mark it for a person.
        print(f"issue #{a.issue} has no {cfg['labels']['trigger']} label; nothing to do")
        return 0
    run = Run(cfg, issue["number"], a.dry)
    saved = None
    if recovering:
        try:
            saved = json.loads(checkpoint.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or not saved:
                raise ValueError("expected a saved run object")
        except (OSError, ValueError) as e:
            quarantine = checkpoint.with_suffix(f".{run.stamp}.invalid")
            checkpoint.replace(quarantine)
            run.ev.add("resume-stopped", issue=run.number, reason=str(e), saved=str(quarantine))
            return 1
    try:
        if saved:
            if not run.resume(issue, saved):
                return 1 if (run.gh.errors or run.retry_error) else 0
        else:
            run.go(issue)
    except Exception as e:  # the ticket must never stay stuck in agent-working
        if run.can_defer() and (isinstance(e, PublicationPending) or NETWORK_FAILURE.search(str(e))):
            run.defer(str(e))
        elif run.resume_data and not run.can_defer() and (
                isinstance(e, PublicationPending) or NETWORK_FAILURE.search(str(e))):
            run.facts.stopped_by = run.exhaustion_reason(str(e))
        else:
            run.facts.stopped_by = f"the run failed: {e}"
        run.ev.add("error", trace=traceback.format_exc()[-3000:])
    return run.finish()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", type=int)
    ap.add_argument("--next", action="store_true", help="take the oldest claimable ticket (the poller runs this)")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    if a.dry:
        return process_ticket(a, cfg)
    home = Path(cfg["home"])
    with lane_lock(home, "issue") as acquired:
        if not acquired or legacy_lane_gate(home, "issue"):
            print("the Issue lane is already running", flush=True)
            return 0
        return process_ticket(a, cfg)


if __name__ == "__main__":
    sys.exit(main())
