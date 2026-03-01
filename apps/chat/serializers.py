from rest_framework import serializers


class ChatRequestSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, required=False)
    message = serializers.CharField(min_length=1, max_length=4000)
    session_id = serializers.CharField(required=False, allow_blank=True)
    debug = serializers.BooleanField(required=False, default=False)


class CitationSerializer(serializers.Serializer):
    source = serializers.CharField()
    chunk_id = serializers.IntegerField()
    snippet = serializers.CharField()


class ActionSerializer(serializers.Serializer):
    category = serializers.CharField()
    type = serializers.CharField()
    label = serializers.CharField()
    url = serializers.URLField()


class ChatResponseSerializer(serializers.Serializer):
    reply = serializers.CharField()
    quest_id = serializers.IntegerField(allow_null=True)
    current_step_no = serializers.IntegerField(allow_null=True)
    step_status = serializers.CharField(allow_null=True, allow_blank=True)
    citations = CitationSerializer(many=True)
    actions = ActionSerializer(many=True, required=False, default=list)
    debug = serializers.JSONField(required=False)
