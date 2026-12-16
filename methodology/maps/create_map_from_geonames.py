"""
Purpose: Create a map visualization from geonames coordinates.
Creator: Carmel
Date: 2026-08-15
"""


import requests
import rdflib
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

import pandas as pd
import geopandas as gpd
import contextily as ctx
import os
from matplotlib import pyplot as plt

geonames = Namespace("http://sws.geonames.org/")
geo = Namespace("http://www.opengis.net/ont/geosparql#")

if __name__ == "__main__":
    # Get all unique GeoNames IDs

    graph = rdflib.Graph()
    graph.bind("geonames", geonames)
    graph.bind("geo", geo)

    ttl_location = r"D:\Github_Repos\SGPL_Thesis_Archive\SGPL_Thesis_Knowledge_Graph.ttl"
    
    graph.parse(ttl_location, format="turtle")

    def create_query(spatial_type):
        query = r"""
            PREFIX sgpl: <https://carmelsuchard.github.io/SGPL_Thesis_Archive/SGPLThesis_ontology#>
            PREFIX dcterms: <http://purl.org/dc/terms/>

            SELECT ?spatialtext ?geonames ?point
            WHERE {
                ?ref a sgpl:%s ;
                    sgpl:spatialText ?spatialtext ;
                    sgpl:refersToPlace ?geonames .
                ?geonames geo:hasGeometry ?coordinate_node .
                ?coordinate_node geo:asWKT ?point .
            }
            """ % spatial_type
        return query

    extent_query = create_query("SpatialExtentReference")
    results = graph.query(extent_query)
    spatial_extent_df = pd.DataFrame(results, columns=["spatial_text", "geonames", "point"])
    spatial_extent_df["type"] = "Focus of a thesis"

    extent_query = create_query("SpatialMentionReference")
    results = graph.query(extent_query)
    spatial_mention_df = pd.DataFrame(results, columns=["spatial_text", "geonames", "point"])
    spatial_mention_df["type"] = "Mentioned in a thesis"

    df = pd.concat([spatial_extent_df, spatial_mention_df], ignore_index=True)

    geoseries = gpd.GeoSeries.from_wkt(df["point"])
    gdf = gpd.GeoDataFrame(df, geometry=geoseries, crs=4326)

    # Color chosen by the "type" column in the DataFrame
    
    # Web basemaps use Web Mercator, so reproject the points before plotting.
    gdf = gdf.to_crs(epsg=3857)

    # Draw mentions first so focus locations appear above them when they overlap.
    plot = gdf[gdf["type"] == "Mentioned in a thesis"].plot(
        marker="o",
        markersize=5,
        figsize=(10, 10),
        alpha=0.5,
        color="orange",
        label="Mentioned in a thesis",
    )
    gdf[gdf["type"] == "Focus of a thesis"].plot(
        ax=plot,
        marker="o",
        markersize=5,
        alpha=0.5,
        color="teal",
        label="Focus of a thesis",
    )
    plot.legend(
        title="Spatial reference type",
        prop={"family": "DejaVu Sans", "size": 8},
        title_fontsize=9,
    )
    ctx.add_basemap(plot, source=ctx.providers.Esri.WorldGrayCanvas)
    plot.set_axis_off()

    output_dir = r"D:\Github_Repos\research-history-of-geography\methodology\maps"
    output_file = os.path.join(output_dir, "spatial_references_map_world.png")

    plt.savefig(output_file, dpi=500, bbox_inches="tight")

    plt.show()
    # Save the figure to a file
