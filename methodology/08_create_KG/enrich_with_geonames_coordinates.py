"""
Purpose: Enrich spatial locations in the knowledge graph with coordinates from GeoNames.
Creator: Carmel
Date: 2026-10-08
"""

import requests
import rdflib
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

import pandas as pd
import os

geonames = Namespace("http://sws.geonames.org/")
geo = Namespace("http://www.opengis.net/ont/geosparql#")


def get_coordinates(geoname_id, username="robert"):
    url = "http://api.geonames.org/getJSON"

    params = {
        "geonameId": geoname_id,
        "username": username
    }

    try:
        r = requests.get(url, params=params)
        r.raise_for_status()  # Raise an error for bad responses
        data = r.json()
        return data.get("lat"), data.get("lng")
    except Exception as e:
        print(f"Error occurred while making the GeoNames request: {e}")
        return None, None

if __name__ == "__main__":
    # Get all unique GeoNames IDs

    graph = rdflib.Graph()
    graph.bind("geonames", geonames)
    graph.bind("geo", geo)

    ttl_location = r"D:\Github_Repos\SGPL_Thesis_Archive\SGPL_Thesis_Knowledge_Graph.ttl"
    
    graph.parse(ttl_location, format="turtle")

    query = r"""
        PREFIX sgpl: <https://carmelsuchard.github.io/SGPL_Thesis_Archive/SGPLThesis_ontology#>
        PREFIX dcterms: <http://purl.org/dc/terms/>

        SELECT ?spatial
        WHERE {
            ?reference sgpl:refersToPlace ?spatial .
        }
        """

    results = graph.query(query)
    df = pd.DataFrame(results, columns=["spatial"])

    for place in set(df["spatial"].dropna()):
        place = URIRef(str(place))
        geoname = str(place).rstrip("/").rsplit("/", 1)[-1]

        lat, lon = get_coordinates(geoname)
        if lat is None or lon is None:
            continue

        geometry_node = BNode(f"geometry_{geoname}")
        wkt = Literal(
            f"POINT({float(lon)} {float(lat)})",
            datatype=geo.wktLiteral,
        )

        graph.add((place, geo.hasGeometry, geometry_node))
        graph.add((geometry_node, RDF.type, geo.Geometry))
        graph.add((geometry_node, geo.asWKT, wkt))
        
    graph.serialize(destination=ttl_location, format="turtle")
