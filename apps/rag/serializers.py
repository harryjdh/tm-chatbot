from rest_framework import serializers


class IngestRequestSerializer(serializers.Serializer):
    s3_uri = serializers.CharField(required=False)
    bucket = serializers.CharField(required=False)
    key = serializers.CharField(required=False)

    def validate(self, attrs):
        if attrs.get("s3_uri"):
            return attrs
        if attrs.get("bucket") and attrs.get("key"):
            return attrs
        raise serializers.ValidationError("Provide either s3_uri or bucket+key")


class IngestResponseSerializer(serializers.Serializer):
    job_id = serializers.IntegerField()
    status = serializers.CharField()
