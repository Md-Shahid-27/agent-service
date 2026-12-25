"""Start the model provider service."""

import asyncio

from runtime.model.service import main

if __name__ == "__main__":
    asyncio.run(main())
