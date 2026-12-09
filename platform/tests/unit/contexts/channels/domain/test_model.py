import pytest

from factory.contexts.channels.domain.model import (
    PARSERS,
    Alert,
    ChannelMessage,
    alerts_from_alertmanager,
    from_email,
    from_slack,
    from_teams,
    from_webhook,
    from_whatsapp,
)
from factory.contexts.shared.domain.errors import ValidationError


def whatsapp(message):
    return {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}


class TestTitle:
    def test_is_the_first_non_blank_line(self):
        assert ChannelMessage("slack", "u", "\n\n  Fix login  \nmore detail").title == "Fix login"

    def test_is_capped_at_120_characters(self):
        assert len(ChannelMessage("slack", "u", "x" * 300).title) == 120

    def test_is_empty_for_blank_text(self):
        assert ChannelMessage("slack", "u", " \n ").title == ""


class TestSlack:
    def test_reads_the_event(self):
        payload = {"event": {"user": "U1", "text": " hello ", "ts": "1.2", "thread_ts": "1.0"}}

        assert from_slack(payload) == ChannelMessage("slack", "U1", "hello", "1.0")

    def test_falls_back_to_the_message_timestamp_as_thread(self):
        assert from_slack({"event": {"user": "U1", "text": "hi", "ts": "1.2"}}).thread == "1.2"
        assert from_slack({"event": {"user": "U1", "text": "hi"}}).thread == ""

    @pytest.mark.parametrize(
        ("payload", "missing"),
        [
            ({}, "user"),
            ({"event": None}, "user"),
            ({"event": {"text": "hi"}}, "user"),
            ({"event": {"user": "U1"}}, "text"),
            ({"event": {"user": "U1", "text": "   "}}, "text"),
            ({"event": {"user": 42, "text": "hi"}}, "user"),
        ],
    )
    def test_refuses_incomplete_events(self, payload, missing):
        with pytest.raises(ValidationError, match=f"no {missing}"):
            from_slack(payload)


class TestTeams:
    def test_prefers_the_sender_name(self):
        payload = {
            "from": {"name": "Ana", "id": "29:1"},
            "text": "deploy please",
            "conversation": {"id": "conv-1"},
        }

        assert from_teams(payload) == ChannelMessage("teams", "Ana", "deploy please", "conv-1")

    def test_falls_back_to_the_sender_id(self):
        message = from_teams({"from": {"id": "29:1"}, "text": "hi"})

        assert (message.sender, message.thread) == ("29:1", "")

    @pytest.mark.parametrize(
        ("payload", "missing"),
        [({"text": "hi"}, "sender"), ({"from": {"name": "Ana"}}, "text")],
    )
    def test_refuses_incomplete_payloads(self, payload, missing):
        with pytest.raises(ValidationError, match=missing):
            from_teams(payload)


class TestEmail:
    def test_reads_plain_json(self):
        message = from_email(
            {"from": "ana@x.test", "subject": "Broken export", "text": "It fails."}
        )

        assert message == ChannelMessage("email", "ana@x.test", "Broken export\n\nIt fails.", "")
        assert message.title == "Broken export"

    def test_reads_an_ses_notification(self):
        payload = {
            "mail": {
                "messageId": "m-1",
                "commonHeaders": {"from": ["Ana <ana@x.test>"], "subject": "Hello"},
            },
            "content": "Body",
        }

        assert from_email(payload) == ChannelMessage(
            "email", "Ana <ana@x.test>", "Hello\n\nBody", "m-1"
        )

    def test_a_subject_alone_is_enough(self):
        assert from_email({"from": "a@x.test", "subject": "Only subject"}).text == "Only subject"

    @pytest.mark.parametrize(
        ("payload", "missing"),
        [
            ({"subject": "s", "text": "t"}, "sender"),
            ({"from": "a@x.test"}, "text"),
            ({"mail": {"commonHeaders": {}}, "text": "t"}, "sender"),
        ],
    )
    def test_refuses_incomplete_mail(self, payload, missing):
        with pytest.raises(ValidationError, match=missing):
            from_email(payload)


class TestWhatsapp:
    def test_reads_the_first_message(self):
        payload = whatsapp({"from": "4915", "text": {"body": "need a report"}, "id": "wamid.1"})

        assert from_whatsapp(payload) == ChannelMessage(
            "whatsapp", "4915", "need a report", "wamid.1"
        )

    @pytest.mark.parametrize(
        "payload",
        [{}, {"entry": []}, {"entry": [{"changes": [{"value": {"messages": []}}]}]}, {"entry": 5}],
    )
    def test_refuses_payloads_without_a_message(self, payload):
        with pytest.raises(ValidationError, match="no message"):
            from_whatsapp(payload)

    @pytest.mark.parametrize(
        ("message", "missing"),
        [({"text": {"body": "hi"}}, "sender"), ({"from": "4915", "type": "image"}, "text")],
    )
    def test_refuses_messages_without_sender_or_text(self, message, missing):
        with pytest.raises(ValidationError, match=missing):
            from_whatsapp(whatsapp(message))


class TestWebhook:
    def test_joins_title_and_text(self):
        message = from_webhook({"sender": "crm", "title": "New field", "text": "Add VAT id"})

        assert message == ChannelMessage("webhook", "crm", "New field\n\nAdd VAT id")
        assert message.title == "New field"

    def test_accepts_requester_and_description_aliases(self):
        message = from_webhook({"requester": "erp", "description": "Sync stock"})

        assert (message.sender, message.text) == ("erp", "Sync stock")

    @pytest.mark.parametrize(
        ("payload", "missing"), [({"title": "t"}, "sender"), ({"sender": "crm"}, "text")]
    )
    def test_refuses_incomplete_payloads(self, payload, missing):
        with pytest.raises(ValidationError, match=missing):
            from_webhook(payload)


def test_every_channel_has_a_parser():
    assert set(PARSERS) == {"slack", "teams", "email", "whatsapp", "webhook"}


class TestAlertmanager:
    def test_keeps_only_firing_alerts(self):
        payload = {
            "alerts": [
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "HighErrorRate",
                        "severity": "critical",
                        "environment": "prod",
                        "project": "shop",
                        "pod": "shop-1",
                    },
                    "annotations": {"summary": "5xx above 5%"},
                },
                {"status": "resolved", "labels": {"alertname": "Old"}},
            ]
        }

        assert alerts_from_alertmanager(payload) == [
            Alert("HighErrorRate", "critical", "5xx above 5%", "prod", "shop", "shop-1")
        ]

    def test_fills_defaults_for_missing_labels(self):
        assert alerts_from_alertmanager({"alerts": [{"status": "firing"}]}) == [
            Alert("alert", "medium", "", "", "", "")
        ]

    def test_falls_back_through_annotations_and_labels(self):
        payload = {
            "alerts": [
                {
                    "status": "firing",
                    "labels": {"alertname": "DiskFull", "namespace": "dev", "service": "db"},
                    "annotations": {"description": "disk at 95%"},
                },
                {"status": "firing", "labels": {"alertname": "NoNotes", "instance": "10.0.0.1"}},
            ]
        }

        described, bare = alerts_from_alertmanager(payload)

        assert (described.summary, described.environment, described.resource) == (
            "disk at 95%",
            "dev",
            "db",
        )
        assert (bare.summary, bare.resource) == ("NoNotes", "10.0.0.1")

    @pytest.mark.parametrize("payload", [{}, {"alerts": None}, {"alerts": []}])
    def test_no_alerts(self, payload):
        assert alerts_from_alertmanager(payload) == []
