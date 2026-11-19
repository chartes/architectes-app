import os
import base64
import datetime
import enum
import mimetypes
import random
import re
import string
import uuid
import time

from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    ForeignKeyConstraint,
    Index,
    desc,
    ForeignKey,
    Table,
    inspect
)
from sqlalchemy.orm import relationship, declarative_base, configure_mappers
from sqlalchemy.ext.associationproxy import association_proxy
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.sql import case
from sqlalchemy.exc import IntegrityError

from app.api.database import Base  # ✅ new import replacing `from app import db`
from app.models.constants import countries_ISO_3166, departments_INSEE_code


# ==========================================================
# ENUM UTILITIES
# ==========================================================

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tiff"}

params_default_relations = lambda bp, delete=True: {
    'back_populates': bp,
    'cascade': "all, delete, delete-orphan" if delete else "",
}


# ==========================================================
# ENUM DEFINITIONS
# ==========================================================

class BaseEnum(enum.Enum):
    @classmethod
    def values(cls):
        """Return list of values of the enum."""
        return [item.value for item in cls]

    @classmethod
    def create_enum(cls, name, data):
        """Create a new Enum dynamically from dict."""
        enum_members = {
            key.replace(' ', '_').replace('-', '_').replace("'", ""): value
            for key, value in data.items()
        }
        return enum.Enum(name, enum_members, type=cls)

    def __str__(self):
        return self.value

    def __repr__(self):
        return self.value


def _get_enum_values(enum_class):
    return (item.value for item in enum_class)


# Create your dynamic Enums
CountryISOEnum = BaseEnum.create_enum("CountryISOEnum", countries_ISO_3166)
DepartementINSEEEnum = BaseEnum.create_enum("DepartementINSEEEnum", departments_INSEE_code)


# =======================================================
# Association tables many-to-many
# =======================================================

# 1️⃣ architect cited by another architect
cf_table = Table(
    "Cf",
    Base.metadata,
    Column("architecte1", Integer, ForeignKey("person.id"), primary_key=True),
    Column("architecte2", Integer, ForeignKey("person.id"), primary_key=True),
)

# 2️⃣ person (non-architect) cited by an architect
personRef_table = Table(
    "PersonRef",
    Base.metadata,
    Column("person_id", Integer, ForeignKey("person.id"), primary_key=True),
    Column("architect_id", Integer, ForeignKey("person.id"), primary_key=True),
)

# batipar : bâtiment par un architecte
builtBy_table = Table(
    "BuiltBy",
    Base.metadata,
    Column("batiment", Integer, ForeignKey("buildings.id"), primary_key=True),
    Column("architecte", Integer, ForeignKey("person.id"), primary_key=True),
)

# lieu_architecte : lieu par un architecte
placeArchitect_table = Table(
    "PlaceArchitect",
    Base.metadata,
    Column("lieu", Integer, ForeignKey("place.id"), primary_key=True),
    Column("architecte", Integer, ForeignKey("person.id"), primary_key=True),
)

# ==========================================================
# MAIN TABLES
# ==========================================================

class Person(Base):
    """Person model."""

    __tablename__ = 'person'

    id = Column(Integer, primary_key=True, autoincrement=True, nullable=False, unique=True)
    name = Column(String, index=True, nullable=False)
    biography = Column(String, nullable=True, default=None)
    bibliography = Column(String, nullable=True, default=None)
    isArchi = Column(Boolean, nullable=False, default=False)

    # ---------------------------------------------------
    # Citations entre architectes
    cites = relationship(
        "Person",
        secondary=cf_table,
        primaryjoin=id == cf_table.c.architecte1,
        secondaryjoin=id == cf_table.c.architecte2,
        backref="cited_by"
    )

    # ---------------------------------------------------
    # Citations des personnes par les architectes
    cited_personnes = relationship(
        "Person",
        secondary=personRef_table,
        primaryjoin=id == personRef_table.c.architect_id,
        secondaryjoin=id == personRef_table.c.person_id,
        backref="cited_by_architectes"
    )

    # ---------------------------------------------------
    # Liens vers les bâtiments
    batiments = relationship(
        "Building",
        secondary=builtBy_table,
        back_populates="architectes"
    )

    # Liens vers les lieux
    lieux = relationship(
        "Place",
        secondary=placeArchitect_table,
        back_populates="architectes"
    )

    def __repr__(self, include_relationships=True):
        data = {
            'id': self.id,
            'name': self.name,
            'biography': self.biography,
            'bibliography': self.bibliography,
            'isArchi': self.isArchi
        }
        return data

    def serialize(self, include_relationships=True):
        data = {
            'id': self.id,
            'name': self.name,
            'biography': self.biography,
            'bibliography': self.bibliography,
            'isArchi': self.isArchi
        }
        if include_relationships:
            data["relationships"] = {}
            data["relationships"]["Cites"] = [{attr.key: getattr(c, attr.key) for attr in inspect(c).mapper.column_attrs} for c in self.cited_personnes]
            data["relationships"]["HasBuilt"] = [{attr.key: getattr(c, attr.key) for attr in inspect(c).mapper.column_attrs} for c in self.batiments]
            data["relationships"]["HasWorkedOn"] = [{attr.key: getattr(c, attr.key) for attr in inspect(c).mapper.column_attrs} for c in self.lieux]
        return data


class Building(Base):
    """Building model."""

    __tablename__ = "buildings"

    id = Column(Integer, primary_key=True, autoincrement=True, nullable=False, unique=True)
    town = Column(String, index=True, nullable=False)
    type = Column(String, index=True, nullable=True)
    placename = Column(String, index=True, nullable=True)

    architectes = relationship(
        "Person",
        secondary=builtBy_table,
        back_populates="batiments"
    )

    def __repr__(self):
        return {
            'id': self.id,
            'town': self.town,
            'building_type': self.type,
            'placename': self.placename
        }

    def serialize(self, include_relationships=True):
        data = {
            'id': self.id,
            'town': self.town,
            'building_type': self.type,
            'placename': self.placename
        }
        if include_relationships:
            data["relationships"] = {}
            data["relationships"]["relatedArchitect"] = [{attr.key: getattr(c, attr.key) for attr in inspect(c).mapper.column_attrs} for c in self.architectes]
        return data

class Place(Base):
    __tablename__ = "place"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # the table columns keep the French names of the source data (place.csv)
    town = Column("commune", String, nullable=True)
    type = Column(String)
    building_name = Column("batiment", String)

    architectes = relationship(
        "Person",
        secondary=placeArchitect_table,
        back_populates="lieux"
    )

    def __repr__(self):
        return {
            'id': self.id,
            'town': self.town,
            'building_type': self.type,
            'building_name': self.building_name
        }

    def serialize(self, include_relationships=True):
        data = {
            'id': self.id,
            'town': self.town,
            'building_type': self.type,
            'building_name': self.building_name
        }
        if include_relationships:
            data["relationships"] = {}
            data["relationships"]["relatedArchitect"] = [
                {attr.key: getattr(c, attr.key) for attr in inspect(c).mapper.column_attrs} for c in self.architectes]
        return data

# ==========================================================
# VALIDATIONS (tables fed by manage.py import-validations)
# ==========================================================

class Territory(Base):
    """Geographic reference: commune, department, region or province, country.

    A location names the finest level the notice allows: the commune when it is known, else the
    department, the region or province, or the country. The upper levels of a commune in use are
    inserted with it, so the hierarchy can always be walked up through parent_code.

    Codes are those of the reference sets: five-digit INSEE code for communes, DEP_xx and REG_xx
    for departments and regions, ISO 3166 alpha-2 for countries, HIST_xxx for territories that
    are gone or have no code.
    """

    __tablename__ = "territoire"

    code = Column(String(12), primary_key=True)
    kind = Column(String, nullable=False)  # "commune", "departement", "region" or "pays"
    label = Column(String, nullable=False)
    parent_code = Column(String(12), ForeignKey("territoire.code"), nullable=True)
    wikidata = Column(String, nullable=True)
    # "(longitude, latitude)", like the long_lat field of the DIL city reference
    long_lat = Column(String, nullable=True)

    parent = relationship("Territory", remote_side=[code])


class Localisation(Base):
    """Attachment of a building, a place or a person to a territory and/or a Wikidata place.

    territory_code gives the finest territory known; wikidata_place gives the place itself when
    it has no code (foreign town, hamlet); long_lat carries the point of the building for the
    map, as "(longitude, latitude)".
    """

    __tablename__ = "localisation"
    __table_args__ = (Index("ix_localisation_entity", "entity_type", "entity_id", unique=True),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_type = Column(String, nullable=False)  # "building", "place" or "person"
    entity_id = Column(Integer, nullable=False)
    territory_code = Column(String(12), ForeignKey("territoire.code"), nullable=True)
    wikidata_place = Column(String, nullable=True)
    # the point of the building itself: it refines the territory, which only gives the centre
    # of the commune. Empty until the building has been placed.
    long_lat = Column(String, nullable=True)
    status = Column(String, nullable=False)  # the French status values written by the import
    source = Column(String, nullable=True)

    territory = relationship("Territory")


class ExternalLink(Base):
    """Identifier of a building or a place in an external resource (Wikidata, CatZArts, Mérimée…)."""

    __tablename__ = "external_link"
    __table_args__ = (Index("ix_external_link_entity", "entity_type", "entity_id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_type = Column(String, nullable=False)  # "building", "place" or "person"
    entity_id = Column(Integer, nullable=False)
    resource = Column(String, nullable=False)
    identifier = Column(String, nullable=False)
    url = Column(String, nullable=True)
    label = Column(String, nullable=True)
    status = Column(String, nullable=False)  # the French status values written by the import
    note = Column(String, nullable=True)


class PersonEdit(Base):
    """Correction applied to a person by the import of the validations (name, architect status).

    Persons promoted to architect here are excluded from the numbering inherited from the
    original site, which is the rank among the 513 published architects and must not move.
    """

    __tablename__ = "person_edit"

    person_id = Column(Integer, ForeignKey("person.id"), primary_key=True)
    added_as_architect = Column(Boolean, nullable=False, default=False)
    previous_name = Column(String, nullable=True)
    previous_is_archi = Column(Boolean, nullable=True)
    source = Column(String, nullable=True)
    note = Column(String, nullable=True)


class BuildingEdit(Base):
    """Name given to a building by the import of the validations, with the previous name.

    The place table often leaves the building column empty: the dedication or proper name comes
    from external research and records. Only the decided rows of noms_batiments.tsv are applied.
    """

    __tablename__ = "building_edit"

    building_id = Column(Integer, ForeignKey("buildings.id"), primary_key=True)
    previous_name = Column(String, nullable=True)
    name = Column(String, nullable=True)
    source = Column(String, nullable=True)
    note = Column(String, nullable=True)


# Create the backref attributes (Person.cited_by, Person.cited_by_architectes)
# now, so they can be used in query options.
configure_mappers()
