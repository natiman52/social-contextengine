from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ingestion.tasks import poll_all_sources


class RunIngestionView(APIView):
    def post(self, request):
        try:
            poll_all_sources.delay(force=True)
        except Exception as exc:
            return Response(
                {"detail": f"Could not queue the source pull: {exc}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)
