"""Basic tests for the Open Data Platform API of Brussel."""

import asyncio
import json
from unittest.mock import patch

import pytest
from aiohttp import ClientError, ClientSession
from aiohttp.web import BaseRequest
from aresponses import Response, ResponsesMockServer

from brussel import ODPBrussel
from brussel.exceptions import ODPBrusselConnectionError, ODPBrusselError

from . import load_fixtures


async def test_json_request(
    aresponses: ResponsesMockServer,
    odp_brussel_client: ODPBrussel,
) -> None:
    """Test JSON response is handled correctly."""
    aresponses.add(
        "bruxellesdata.opendatasoft.com",
        "/api/records/1.0/test",
        "GET",
        aresponses.Response(
            status=200,
            headers={"Content-Type": "application/json"},
            text=load_fixtures("garages.json"),
        ),
    )
    response = await odp_brussel_client._request("test")
    assert response is not None
    await odp_brussel_client.close()


async def test_internal_session(aresponses: ResponsesMockServer) -> None:
    """Test internal session is handled correctly."""
    aresponses.add(
        "bruxellesdata.opendatasoft.com",
        "/api/records/1.0/test",
        "GET",
        aresponses.Response(
            status=200,
            headers={"Content-Type": "application/json"},
            text=load_fixtures("garages.json"),
        ),
    )
    async with ODPBrussel() as client:
        await client._request("test")


async def test_timeout(aresponses: ResponsesMockServer) -> None:
    """Test request timeout from the Open Data Platform API of Brussel."""

    # Faking a timeout by sleeping
    async def response_handler(_: BaseRequest) -> Response:
        await asyncio.sleep(0.2)
        return aresponses.Response(
            body="Goodmorning!",
            text=load_fixtures("garages.json"),
        )

    aresponses.add(
        "bruxellesdata.opendatasoft.com",
        "/api/records/1.0/test",
        "GET",
        response_handler,
    )

    async with ClientSession() as session:
        client = ODPBrussel(
            session=session,
            request_timeout=0.1,
        )
        with pytest.raises(ODPBrusselConnectionError):
            assert await client._request("test")


async def test_content_type(
    aresponses: ResponsesMockServer,
    odp_brussel_client: ODPBrussel,
) -> None:
    """Test request content type error from Open Data Platform API of Brussel."""
    aresponses.add(
        "bruxellesdata.opendatasoft.com",
        "/api/records/1.0/test",
        "GET",
        aresponses.Response(
            status=200,
            headers={"Content-Type": "blabla/blabla"},
        ),
    )
    with pytest.raises(ODPBrusselError):
        assert await odp_brussel_client._request("test")


async def test_client_error() -> None:
    """Test request client error from the Open Data Platform API of Brussel."""
    async with ClientSession() as session:
        client = ODPBrussel(session=session)
        with (
            patch.object(
                session,
                "request",
                side_effect=ClientError,
            ),
            pytest.raises(ODPBrusselConnectionError),
        ):
            assert await client._request("test")


async def test_all_garages_pages(odp_brussel_client: ODPBrussel) -> None:
    """Continue from the actual offset until all records have been read."""
    records = json.loads(load_fixtures("garages.json"))["records"]
    pages = [
        {"nhits": len(records), "records": records[:3]},
        {"nhits": len(records), "records": records[3:]},
    ]
    with patch.object(odp_brussel_client, "_request", side_effect=pages) as request:
        garages = await odp_brussel_client.all_garages()

    assert [garage.garage_id for garage in garages] == [
        record["recordid"] for record in records
    ]
    assert request.call_args_list[0].kwargs["params"]["start"] == 0
    assert request.call_args_list[1].kwargs["params"]["start"] == 3


@pytest.mark.parametrize(
    ("count", "record_id"),
    [(3, "second"), (2, "first"), (2, None), (2, " "), (2, "")],
)
async def test_invalid_garage_collection(
    odp_brussel_client: ODPBrussel,
    count: int,
    record_id: str | None,
) -> None:
    """Reject changing totals, repeated IDs and missing IDs."""
    record = json.loads(load_fixtures("garages.json"))["records"][0]
    pages = [
        {"nhits": 2, "records": [record | {"recordid": "first"}]},
        {"nhits": count, "records": [record | {"recordid": record_id}]},
    ]
    with (
        patch.object(odp_brussel_client, "_request", side_effect=pages),
        pytest.raises(ODPBrusselError),
    ):
        await odp_brussel_client.all_garages()


async def test_incomplete_garage_collection(odp_brussel_client: ODPBrussel) -> None:
    """Do not return the partial sample when a later page is empty."""
    first = json.loads(load_fixtures("garages.json"))
    pages = [first, {"nhits": first["nhits"], "records": []}]
    with (
        patch.object(odp_brussel_client, "_request", side_effect=pages),
        pytest.raises(ODPBrusselError),
    ):
        await odp_brussel_client.all_garages()
