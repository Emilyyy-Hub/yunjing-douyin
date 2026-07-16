class VggtError(RuntimeError):
    """Base error for the optional VGGT integration."""


class VggtConfigurationError(VggtError):
    pass


class VggtFramesNotFoundError(VggtError):
    pass


class VggtCudaUnavailableError(VggtError):
    pass


class VggtExecutionError(VggtError):
    pass
