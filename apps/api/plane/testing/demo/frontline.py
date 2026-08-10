# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""What the field reported, and what the team said about it.

The overview's frontline and noticeboard panels are both invisible until somebody has used
them: a project with no intake shows no frontline, and a project with no announcements shows
an empty board. That is the right behaviour in production and useless in a demo, where the
whole point is to see what the surfaces do.

So this module seeds one plausible week of that traffic -- six reports in different triage
states, five of them from three accounts and one nobody has attributed yet, and eight
announcements filed under topics that are not all engineering. Nothing here is required by
the product; it exists so the panels have something to say.

Both counts are chosen against a threshold rather than picked for looks. The unattributed
report is the pile the frontline panel exists to surface, and the eight announcements are
what makes the board's grouping and its per-section cap do anything at all.

The account names are invented and the grouping property is created here rather than in
`scaffolding.PROPERTY_DEFINITIONS`, because it is the one property carrying
`is_grouping_dimension` and that flag is what the frontline panel keys off. Keeping it
beside the intake rows it explains means a reader of this file sees the whole mechanism at
once.
"""

from django.utils import timezone

from plane.db.models import (
    EntityUpdate,
    EntityUpdateLabel,
    Intake,
    IntakeIssue,
    Issue,
    IssueType,
    State,
    WorkItemProperty,
    WorkItemPropertyOption,
    WorkItemPropertyValue,
)

#: The dimension the overview groups intake by. Named in Chinese like the rest of the seed's
#: project-specific vocabulary, to make the point that no part of it is known to the code.
GROUPING_PROPERTY = "合作客戶"

ACCOUNTS = (
    ("acme", "Acme 物流"),
    ("northwind", "Northwind 零售"),
    ("globex", "Globex 製造"),
)

# `IntakeIssueStatus` values, spelled out so the seeded board shows all three answers the
# panel folds them into rather than a queue that is uniformly untriaged.
PENDING, ACCEPTED, REJECTED = -2, 1, -1

# (title, account values, status, what the report was about)
REPORTS = (
    (
        "月結報表匯出逾時,超過 5,000 筆就中斷",
        ["acme"],
        PENDING,
        "客戶月底結帳卡住,已影響三個分公司。",
    ),
    (
        "登入偶發失敗,重試一次就成功",
        ["acme", "northwind"],
        PENDING,
        "兩個客戶同一週回報,疑似同一個 session 問題。",
    ),
    (
        "希望訂單列表能記住上次的篩選條件",
        ["northwind"],
        ACCEPTED,
        "已排入下個 sprint,屬於體驗改善而非缺陷。",
    ),
    (
        "批次匯入的錯誤訊息看不懂是哪一列出錯",
        ["globex"],
        ACCEPTED,
        "已排入,順便補上行號與欄位名。",
    ),
    (
        "想要一個能自己設計欄位的報表產生器",
        ["globex"],
        REJECTED,
        "婉拒:超出這個產品的範圍,已建議改用既有的匯出加試算表。",
    ),
    # No account. The frontline panel's whole reason to exist is the pile nobody has
    # attributed yet -- a demo where every report already carries a customer shows the
    # panel working and the problem it solves nowhere. This one arrives the way real
    # intake does: a subject line, no idea whose it is, waiting for a triager.
    (
        "結帳頁在手機上按了沒反應",
        [],
        PENDING,
        "轉信進來的,寄件者沒有署名,也還沒有人認領是哪一家的問題。",
    ),
)

# (status, description, topic label names)
ANNOUNCEMENTS = (
    (
        "off_track",
        "Acme 月結報表匯出逾時已升級為 P1。結帳窗口在月底前四天,若這週未修完會影響對方三個分公司,"
        "業務已先口頭致歉。修法與時程今天下班前回覆。",
        ("客戶承諾",),
    ),
    (
        "on_track",
        "下季主打「批次作業可觀測性」。市場端希望在九月的產業展前有可展示的版本,"
        "所以匯入錯誤訊息與批次進度條這兩件會優先於既有技術債。",
        ("跨團隊相依",),
    ),
    (
        "at_risk",
        "金流團隊的稽核回寫介面延後兩週,我們這邊的驗收案例先擋著。若下週三前仍未收到接口文件,"
        "本季的法規稽核項目要重新評估範圍。",
        ("法規稽核", "跨團隊相依"),
    ),
    (
        "on_track",
        "匯入錯誤訊息改版已進本 sprint。錯誤會標到行號與欄位名,文案待設計確認後才凍結,但資料結構不再動,後端可以先接。",
        ("需 UX 確認",),
    ),
    (
        "on_track",
        "批次進度條的事件流已經打通,前端剩下輪詢改推播。平台組的訊息匯流排這週給我們一個測試 topic,"
        "不需要等他們整個改版完成。",
        ("跨團隊相依",),
    ),
    (
        "on_track",
        "常駐維運改成兩人輪值,每個 sprint 固定佔用一人份產能。這不是新增工作,是把一直在做但沒被算進去的事寫進容量。",
        ("常駐維運",),
    ),
    (
        "at_risk",
        "上期順延的三張單全部集中在同一個人身上。這週如果沒有拆開,下個 sprint 的承諾要先扣掉這部分再算。",
        ("上期順延", "跨團隊相依"),
    ),
    (
        "off_track",
        "訂單狀態機的權宜實作擋到批次重試了。原本排在下一季償還,現在得提前,否則批次可觀測性做完也看不到正確的狀態。",
        ("技術債",),
    ),
)


def create_frontline(workspace, project, owner, labels):
    """Intake tagged by account, plus the announcements a team would post about it."""
    dimension = _create_dimension(workspace, project)
    intake = _project_intake(workspace, project, owner)
    bug_type = IssueType.objects.filter(workspace=workspace, name="Bug").first()
    states = _report_states(project)

    reports = [
        _file_report(workspace, project, owner, intake, dimension, bug_type, states, report) for report in REPORTS
    ]
    announcements = _post_announcements(workspace, project, owner, labels)
    return {"dimension": dimension, "reports": reports, "announcements": announcements}


def _create_dimension(workspace, project):
    """The property the overview groups by. One per project, enforced by the database."""
    prop = WorkItemProperty.objects.create(
        project=project,
        workspace=workspace,
        name=GROUPING_PROPERTY,
        description="回報這件事的客戶。多選,因為同一個問題常常不只一家碰到。",
        kind=WorkItemProperty.Kind.MULTI_SELECT,
        is_grouping_dimension=True,
        sort_order=500,
    )
    for index, (value, label) in enumerate(ACCOUNTS):
        WorkItemPropertyOption.objects.create(
            property=prop,
            project=project,
            workspace=workspace,
            label=label,
            value=value,
            sort_order=(index + 1) * 1000,
        )
    return prop


def _project_intake(workspace, project, owner):
    """The project's intake. `create_project` may already have made one; reuse it."""
    intake = Intake.objects.filter(project=project).first()
    if intake:
        return intake
    return Intake.objects.create(
        workspace=workspace, project=project, name=f"{project.name} intake", created_by=owner, is_default=True
    )


def _report_states(project):
    """Where a report sits before and after somebody accepts it.

    `IntakeIssueViewSet.create` files everything into triage and
    `IntakeIssueSerializer.update` moves it to the default state on acceptance, which is
    what keeps an unaccepted report out of `Issue.issue_objects` -- the manager excludes the
    triage group, and every count on the overview goes through it.

    This module writes `Issue` rows directly, so it has to reproduce that rule itself.
    Without it `Issue.save` supplies the default state to everything, and a report the
    frontline panel calls "waiting" is simultaneously inside the progress denominator and
    eligible for Needs attention -- the demo showing three panels that disagree about
    whether the same report is work the team has taken on.
    """
    states = {
        "triage": State.triage_objects.filter(project=project).first(),
        "accepted": State.objects.filter(project=project, default=True).first(),
    }
    # Loudly, because the failure is otherwise invisible: `Issue.save` fills a null state in
    # with the project default, so a missing triage state would put every untriaged report
    # back into the progress bar and the seed would go on reporting success.
    missing = [name for name, state in states.items() if state is None]
    if missing:
        raise RuntimeError(f"{project.name} has no {' or '.join(missing)} state to file intake into")
    return states


def _file_report(workspace, project, owner, intake, dimension, bug_type, states, report):
    name, accounts, status, note = report
    issue = Issue.objects.create(
        workspace=workspace,
        project=project,
        name=name,
        description_html=f"<p>{note}</p>",
        type=bug_type,
        created_by=owner,
        # Accepting is the act that admits a report into the project's work; until then it
        # sits in triage and no count on the overview sees it. A declined report never got
        # that far, so it stays in triage too.
        state=states["accepted"] if status == ACCEPTED else states["triage"],
        # Priority is deliberately left at the default. Something arriving from outside the
        # team has not been triaged yet, and stamping one here would pretend it had.
    )
    # An unattributed report has no value row at all, which is what `_dimension_values`
    # reads: it skips a null or empty value, and an issue with no entry falls into the
    # untagged bucket. Writing an empty list would land in the same pile but would claim
    # somebody opened the field and left it blank -- a different fact about the report.
    if accounts:
        WorkItemPropertyValue.objects.create(
            workspace=workspace, project=project, property=dimension, issue=issue, value=accounts
        )
    return IntakeIssue.objects.create(
        workspace=workspace,
        project=project,
        intake=intake,
        issue=issue,
        status=status,
        source="EMAIL",
        source_email="support@example.com",
        created_by=owner,
    )


def _post_announcements(workspace, project, owner, labels):
    """Eight posts, not all of which are about engineering.

    That mix is the point. A noticeboard that only carries sprint status is a status thread
    under a different name; the reason to put topics on it is that a market deadline and a
    customer escalation belong on the same board as the release date they both move.

    Eight rather than three because the board's sort, group and cap controls are what a
    reader reaches for once a board is too long to read, and three posts cannot show any of
    them working: `SECTION_PREVIEW` is 3, so nothing is ever collapsible and grouping just
    renders three sections of one. `on_track` carries four and `跨團隊相依` carries four, so
    both groupings produce one section that caps and offers the rest.
    """
    now = timezone.now()
    posted = []
    for index, (status, description, topic_names) in enumerate(ANNOUNCEMENTS):
        update = EntityUpdate.objects.create(
            workspace=workspace,
            project=project,
            entity_name=EntityUpdate.EntityName.PROJECT,
            entity_identifier=project.id,
            status=status,
            description=description,
            actor=owner,
            created_by=owner,
        )
        # Newest first in the panel, so the oldest post is backdated furthest.
        EntityUpdate.objects.filter(pk=update.pk).update(
            created_at=now - timezone.timedelta(days=len(ANNOUNCEMENTS) - index)
        )
        for topic_name in topic_names:
            topic = labels.get(topic_name)
            if topic:
                EntityUpdateLabel.objects.create(
                    workspace=workspace, project=project, entity_update=update, label=topic
                )
        posted.append(update)
    return posted
