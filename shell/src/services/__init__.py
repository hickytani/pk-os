"""Local PK OS service APIs shared by applications in one desktop session."""

from .client import PKServiceClient, ServiceUnavailable

__all__ = ["PKServiceClient", "ServiceUnavailable"]
