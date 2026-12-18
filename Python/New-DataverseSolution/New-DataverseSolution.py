#!/usr/bin/env python3
"""Build an unmanaged Dataverse solution (.zip) of tables, columns and choices from a JSON file.

Usage:
    python3 New-DataverseSolution.py example-solution.json                 # writes <UniqueName>_<version>_unmanaged.zip
    python3 New-DataverseSolution.py my-solution.json -o out/MySolution.zip
    python3 New-DataverseSolution.py my-solution.json --publisher-from Exported_managed.zip
    python3 New-DataverseSolution.py my-solution.json --dry-run            # check the file and list what it would build
    python3 New-DataverseSolution.py my-solution.json --keep-folder build  # also keep the unpacked files

The JSON file names the solution, the publisher, global choices, environment
variables and the tables with their columns (see example-solution.json and the
README). The zip is the packed format Power Apps imports (Solutions > Import):
solution.xml, customizations.xml, [Content_Types].xml and one folder per
environment variable.

Each table is a standard, user-owned table. Its system columns (owner, created
by, status and the rest), table settings and system relationships come from
table-template.xml, a real Dataverse export. Column types: text, memo, int,
decimal, bool, choice (global), localchoice, datetime, date, file and lookup.
Forms and views are left out: Dataverse makes the default ones when it creates
the table.

Standard library only. Python 3.9+.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "table-template.xml")
XSI = "http://www.w3.org/2001/XMLSchema-instance"
ORG = 'OrganizationVersion="9.2.0.0" OrganizationSchemaType="Full" CRMServerServiceabilityVersion="9.2.0.0"'
ENV_TYPES = {"string": 100000000, "number": 100000001, "boolean": 100000002, "json": 100000003}
COLUMN_TYPES = ("text", "memo", "int", "decimal", "bool", "choice", "localchoice", "datetime", "date", "file", "lookup")
ID_NAMESPACE = uuid.UUID("6b1f0c2e-3d4a-5b6c-8d7e-9f0a1b2c3d4e")   # stable ids: same name in, same GUID out
DEFAULT_APP_ICON = "953b9fac-1e5e-e611-80d6-00155ded156f"         # Dataverse's built-in default app icon
# Form control class ids (Dataverse form XML schema)
CONTROL = {"text": "4273EDBD-AC1D-40d3-9FB2-095C621B552D", "email": "ADA2203E-B4CD-49BE-9DDF-234642B43B52",
           "url": "71716B6C-711E-476C-8AB8-5D11542BFB47", "phone": "8C10015A-B339-4982-9474-A95FE05631A5",
           "textarea": "E0DECE4B-6FC8-4a8f-A065-082708572369", "memo": "E0DECE4B-6FC8-4a8f-A065-082708572369",
           "int": "C6D124CA-7EDA-4a60-AEA9-7FB8D318B68F", "decimal": "C3EFE0C3-0EC6-42be-8349-CBD9079DFD8E",
           "bool": "B0C6723A-8503-4fd7-BB28-C8A06AC933C2", "choice": "3EF39988-22BB-4f0b-BBBE-64B5A3748AEE",
           "localchoice": "3EF39988-22BB-4f0b-BBBE-64B5A3748AEE", "state": "3EF39988-22BB-4f0b-BBBE-64B5A3748AEE",
           "status": "5D68B988-0661-4db2-BC3E-17598AD3BE6C", "datetime": "5B773807-9FB2-42db-97C3-7A91EFF8ADFF",
           "date": "5B773807-9FB2-42db-97C3-7A91EFF8ADFF", "lookup": "270BD3DB-D9AF-4782-9025-509E298DEC0A",
           "subgrid": "E7A81278-8635-4D9E-8D4D-59480B391C5B"}
# System columns every standard table has, usable in views and forms
SYSTEM_COLUMNS = {"createdon": ("datetime", "Created On"), "modifiedon": ("datetime", "Modified On"),
                  "createdby": ("lookup", "Created By"), "modifiedby": ("lookup", "Modified By"),
                  "ownerid": ("lookup", "Owner"), "statecode": ("state", "Status"), "statuscode": ("status", "Status Reason")}
OPERATORS = {"eq", "ne", "gt", "ge", "lt", "le", "like", "not-like", "null", "not-null", "in", "not-in", "eq-userid",
             "ne-userid", "today", "yesterday", "this-week", "this-month", "last-x-days", "next-x-days"}
NO_VALUE = {"null", "not-null", "eq-userid", "ne-userid", "today", "yesterday", "this-week", "this-month"}
ACCESS = {"read": ["Read", "AppendTo"], "write": ["Create", "Read", "Write", "Append", "AppendTo"],
          "full": ["Create", "Read", "Write", "Delete", "Append", "AppendTo", "Assign", "Share"]}
LEVELS = {"user": "Basic", "businessunit": "Local", "parentchild": "Deep", "organization": "Global"}
CMT_TYPES = {"text": "string", "memo": "string", "int": "number", "decimal": "decimal", "bool": "bool",
             "choice": "optionsetvalue", "localchoice": "optionsetvalue", "datetime": "datetime", "date": "datetime",
             "lookup": "entityreference"}

ET.register_namespace("xsi", XSI)


class ConfigError(Exception):
    pass


# ---------------------------------------------------------------- helpers

def q(text):
    """Quoted, escaped XML attribute value."""
    return quoteattr(text or "")


def labels(text, lang):
    return '<labels><label description=%s languagecode="%d" /></labels>' % (q(text), lang)


def names_block(tag, text, lang):
    """<displaynames>/<Descriptions> block."""
    inner = {"displaynames": "displayname", "Descriptions": "Description"}[tag]
    return '<%s><%s description=%s languagecode="%d" /></%s>' % (tag, inner, q(text), lang, tag)


# ---------------------------------------------------------------- columns

def column_xml(table, col, cfg):
    """One custom <attribute>, laid out as Dataverse exports it."""
    lang, ver = cfg["language"], cfg["version"]
    kind, schema = col["type"], col["schemaName"]
    low = schema.lower()
    disp, desc = col.get("displayName", schema), col.get("description", "")
    mask, ime = "ValidForAdvancedFind|ValidForForm|ValidForGrid", "auto"
    upd = cre = cms = cmr = cmis = 1
    searchable = 1 if col.get("searchable") else 0
    retrievable = 0
    dtype = kind
    if kind == "text":
        dtype, n = "nvarchar", col.get("maxLength", 100)
        spec = "<Format>%s</Format><MaxLength>%d</MaxLength><Length>%d</Length>" % (col.get("format", "text"), n, 2 * n)
    elif kind == "memo":
        dtype = "ntext"
        spec = "<Format></Format><MaxLength>%d</MaxLength>" % col.get("maxLength", 4000)
    elif kind == "int":
        dtype, ime = "int", "disabled"
        spec = "<Format>none</Format><MinValue>%d</MinValue><MaxValue>%d</MaxValue>" % (
            col.get("min", -2147483648), col.get("max", 2147483647))
    elif kind == "decimal":
        spec = "<MinValue>%s</MinValue><MaxValue>%s</MaxValue><Accuracy>%d</Accuracy>" % (
            col.get("min", -100000000000), col.get("max", 100000000000), col.get("precision", 2))
    elif kind == "bool":
        dtype = "bit"
        spec = ('<AppDefaultValue>%d</AppDefaultValue><optionset Name="%s_%s"><OptionSetType>bit</OptionSetType>'
                "<IntroducedVersion>%s</IntroducedVersion><IsCustomizable>1</IsCustomizable>%s%s<options>"
                '<option value="1">%s</option><option value="0">%s</option></options></optionset>') % (
            1 if col.get("default") else 0, table["schemaName"].lower(), low, ver,
            names_block("displaynames", disp, lang), names_block("Descriptions", "", lang),
            labels(col.get("trueLabel", "Yes"), lang), labels(col.get("falseLabel", "No"), lang))
    elif kind == "choice":
        dtype = "picklist"
        values = cfg["choice_values"][col["choice"]]
        default = values[col["default"]] if "default" in col else -1
        spec = "<AppDefaultValue>%d</AppDefaultValue><OptionSetName>%s</OptionSetName>" % (default, col["choice"])
    elif kind == "localchoice":
        dtype = "picklist"
        values = {o: cfg["option_base"] + i for i, o in enumerate(col["options"])}
        default = values[col["default"]] if "default" in col else -1
        opts = "".join('<option value="%d" IsHidden="0">%s</option>' % (v, labels(o, lang)) for o, v in values.items())
        spec = ('<AppDefaultValue>%d</AppDefaultValue><optionset Name="%s_%s"><OptionSetType>picklist</OptionSetType>'
                "<IntroducedVersion>%s</IntroducedVersion><IsCustomizable>1</IsCustomizable>%s%s<options>%s</options></optionset>") % (
            default, table["schemaName"].lower(), low, ver,
            names_block("displaynames", disp, lang), names_block("Descriptions", desc, lang), opts)
    elif kind in ("datetime", "date"):
        dtype = "datetime"
        behavior = {"userlocal": 1, "dateonly": 2, "timezoneindependent": 3}[
            col.get("behavior", "dateonly" if kind == "date" else "userlocal").lower()]
        spec = ("<Format>%s</Format><CanChangeDateTimeBehavior>1</CanChangeDateTimeBehavior><Behavior>%d</Behavior>"
                % ("date" if kind == "date" else "datetime", behavior))
    elif kind == "lookup":
        spec = "<LookupStyle>single</LookupStyle><LookupTypes />"
    elif kind == "file":
        mask, ime, upd, cre, cms, cmr, cmis = "ValidForForm|ValidForGrid", "disabled", 0, 0, 0, 0, 0
        spec = "<MaxValue>%d</MaxValue>" % col.get("maxSizeKB", 32768)
    else:
        raise ConfigError("%s.%s: unknown column type %r" % (table["schemaName"], schema, kind))
    if col.get("primaryName"):
        mask = "PrimaryName|ValidForAdvancedFind|ValidForForm|ValidForGrid|RequiredForForm"
        searchable = retrievable = 1
    return (
        '<attribute PhysicalName="%s"><Type>%s</Type><Name>%s</Name><LogicalName>%s</LogicalName>'
        "<RequiredLevel>%s</RequiredLevel><DisplayMask>%s</DisplayMask><ImeMode>%s</ImeMode>"
        "<ValidForUpdateApi>%d</ValidForUpdateApi><ValidForReadApi>1</ValidForReadApi><ValidForCreateApi>%d</ValidForCreateApi>"
        "<IsCustomField>1</IsCustomField><IsAuditEnabled>%d</IsAuditEnabled><IsSecured>0</IsSecured>"
        "<IntroducedVersion>%s</IntroducedVersion><IsCustomizable>1</IsCustomizable><IsRenameable>1</IsRenameable>"
        "<CanModifySearchSettings>%d</CanModifySearchSettings><CanModifyRequirementLevelSettings>%d</CanModifyRequirementLevelSettings>"
        "<CanModifyAdditionalSettings>1</CanModifyAdditionalSettings><SourceType>0</SourceType>"
        "<IsGlobalFilterEnabled>0</IsGlobalFilterEnabled><IsSortableEnabled>0</IsSortableEnabled>"
        "<CanModifyGlobalFilterSettings>1</CanModifyGlobalFilterSettings><CanModifyIsSortableSettings>%d</CanModifyIsSortableSettings>"
        "<IsDataSourceSecret>0</IsDataSourceSecret><AutoNumberFormat></AutoNumberFormat>"
        "<IsSearchable>%d</IsSearchable><IsFilterable>0</IsFilterable><IsRetrievable>%d</IsRetrievable><IsLocalizable>0</IsLocalizable>"
        "%s%s%s</attribute>"
    ) % (schema, dtype, low, low, "required" if col.get("required") else "none", mask, ime, upd, cre,
         0 if col.get("audit") is False else 1, ver, cms, cmr, cmis, searchable, retrievable, spec,
         names_block("displaynames", disp, lang), names_block("Descriptions", desc, lang))


# ---------------------------------------------------------------- tables and relationships

def table_xml(table, cfg):
    schema = table["schemaName"]
    low = schema.lower()
    xml = cfg["template"]
    for token, value in (("__SCHEMA__", schema), ("__LOW__", low),
                         ("__SET__", table.get("entitySetName", low + "s")),
                         ("__DISPLAY__", escape(table["displayName"], {'"': "&quot;"})),
                         ("__PLURAL__", escape(table.get("pluralName", table["displayName"] + "s"), {'"': "&quot;"})),
                         ("__DESC__", escape(table.get("description", ""), {'"': "&quot;"})),
                         ("__VERSION__", cfg["version"])):
        xml = xml.replace(token, value)
    xml = xml.replace('languagecode="1033"', 'languagecode="%d"' % cfg["language"])
    primary = dict(table["primaryName"], type="text", primaryName=True)
    primary.setdefault("displayName", "Name")
    primary.setdefault("description", "Primary name of the row.")
    columns = [primary] + table.get("columns", [])
    xml = xml.replace("<!--CUSTOM_ATTRIBUTES-->", "".join(column_xml(table, c, cfg) for c in columns))
    views = "".join(view_xml(table, v, cfg) for v in table.get("views", []))
    forms = "".join(form_xml(table, f, cfg) for f in table.get("forms", []))
    xml = re.sub(r"<SavedQueries\s*/>", "<SavedQueries><savedqueries>%s</savedqueries></SavedQueries>" % views if views else "<SavedQueries />", xml)
    xml = re.sub(r"<FormXml\s*/>", '<FormXml><forms type="main">%s</forms></FormXml>' % forms if forms else "<FormXml />", xml)
    return xml


def relationship_xml(name, referencing, referenced, attribute, description, ver, lang, cascade_delete=None, roles=False):
    custom = roles
    return (
        '<EntityRelationship Name="%s"><EntityRelationshipType>OneToMany</EntityRelationshipType>'
        "<IsCustomizable>1</IsCustomizable><IntroducedVersion>%s</IntroducedVersion><IsHierarchical>0</IsHierarchical>"
        "<ReferencingEntityName>%s</ReferencingEntityName><ReferencedEntityName>%s</ReferencedEntityName>"
        "<CascadeAssign>NoCascade</CascadeAssign><CascadeDelete>%s</CascadeDelete><CascadeReparent>NoCascade</CascadeReparent>"
        "<CascadeShare>NoCascade</CascadeShare><CascadeUnshare>NoCascade</CascadeUnshare>%s"
        "<ReferencingAttributeName>%s</ReferencingAttributeName>"
        '<RelationshipDescription><Descriptions><Description description=%s languagecode="%d" /></Descriptions></RelationshipDescription>'
        "%s</EntityRelationship>"
    ) % (name, ver, referencing, referenced, cascade_delete or "NoCascade",
         "<CascadeRollupView>NoCascade</CascadeRollupView><IsValidForAdvancedFind>1</IsValidForAdvancedFind>" if custom else "",
         attribute, q(description), lang,
         ("<EntityRelationshipRoles><EntityRelationshipRole><NavPaneDisplayOption>UseCollectionName</NavPaneDisplayOption>"
          "<NavPaneArea>Details</NavPaneArea><NavPaneOrder>10000</NavPaneOrder><NavigationPropertyName>%s</NavigationPropertyName>"
          "<RelationshipRoleType>1</RelationshipRoleType></EntityRelationshipRole><EntityRelationshipRole>"
          "<NavigationPropertyName>%s</NavigationPropertyName><RelationshipRoleType>0</RelationshipRoleType>"
          "</EntityRelationshipRole></EntityRelationshipRoles>" % (attribute, name)) if custom else "")


def system_relationships(schema, ver, lang):
    low = schema.lower()
    return [relationship_xml(n, schema, ref, a, d, ver, lang) for n, ref, a, d in (
        ("business_unit_" + low, "BusinessUnit", "OwningBusinessUnit", "Unique identifier for the business unit that owns the record"),
        ("owner_" + low, "Owner", "OwnerId", "Owner Id"),
        ("team_" + low, "Team", "OwningTeam", "Unique identifier for the team that owns the record."),
        ("user_" + low, "SystemUser", "OwningUser", "Unique identifier for the user that owns the record."),
        ("lk_%s_createdby" % low, "SystemUser", "CreatedBy", "Unique identifier of the user who created the record."),
        ("lk_%s_modifiedby" % low, "SystemUser", "ModifiedBy", "Unique identifier of the user who modified the record."))]


def lookup_name(table, col):
    return col.get("relationshipName") or "%s_%s_%s" % (
        table["schemaName"], re.sub(r"^[^_]+_", "", col["schemaName"]), col["target"])


# ---------------------------------------------------------------- choices, environment variables, solution.xml

def global_choice_xml(choice, cfg):
    lang = cfg["language"]
    opts = "".join('<option value="%d">%s</option>' % (v, labels(o, lang))
                   for o, v in cfg["choice_values"][choice["name"]].items())
    return ('<optionset Name="%s" localizedName=%s><OptionSetType>picklist</OptionSetType><IsGlobal>1</IsGlobal>'
            "<IntroducedVersion>%s</IntroducedVersion><IsCustomizable>1</IsCustomizable>%s%s<options>%s</options></optionset>") % (
        choice["name"], q(choice.get("displayName", choice["name"])), cfg["version"],
        names_block("displaynames", choice.get("displayName", choice["name"]), lang),
        names_block("Descriptions", choice.get("description", ""), lang), opts)


def env_var_xml(var, cfg):
    lang = cfg["language"]
    return ('<environmentvariabledefinition schemaname="%s">'
            '<description default=%s><label description=%s languagecode="%d" /></description>'
            '<displayname default=%s><label description=%s languagecode="%d" /></displayname>'
            "<introducedversion>%s</introducedversion><iscustomizable>1</iscustomizable>"
            "<isrequired>%d</isrequired><secretstore>0</secretstore><type>%d</type></environmentvariabledefinition>") % (
        var["schemaName"], q(var.get("description", "")), q(var.get("description", "")), lang,
        q(var.get("displayName", var["schemaName"])), q(var.get("displayName", var["schemaName"])), lang,
        cfg["version"], 1 if var.get("required") else 0, ENV_TYPES[var.get("type", "string").lower()])


def publisher_xml(pub, lang):
    address = ("<Address><AddressNumber>%d</AddressNumber><AddressTypeCode>1</AddressTypeCode>"
               + "".join('<%s xsi:nil="true"></%s>' % (t, t) for t in (
                   "City", "County", "Country", "Fax", "FreightTermsCode", "ImportSequenceNumber", "Latitude",
                   "Line1", "Line2", "Line3", "Longitude", "Name", "PostalCode", "PostOfficeBox", "PrimaryContactName"))
               + "<ShippingMethodCode>1</ShippingMethodCode>"
               + "".join('<%s xsi:nil="true"></%s>' % (t, t) for t in (
                   "StateOrProvince", "Telephone1", "Telephone2", "Telephone3", "TimeZoneRuleVersionNumber",
                   "UPSZone", "UTCOffset", "UTCConversionTimeZoneCode"))
               + "</Address>")
    return ("<Publisher><UniqueName>%s</UniqueName><LocalizedNames><LocalizedName description=%s languagecode=\"%d\" /></LocalizedNames>"
            "<Descriptions /><EMailAddress xsi:nil=\"true\"></EMailAddress><SupportingWebsiteUrl xsi:nil=\"true\"></SupportingWebsiteUrl>"
            "<CustomizationPrefix>%s</CustomizationPrefix><CustomizationOptionValuePrefix>%d</CustomizationOptionValuePrefix>"
            "<Addresses>%s%s</Addresses></Publisher>") % (
        pub["uniqueName"], q(pub.get("displayName", pub["uniqueName"])), lang, pub["prefix"],
        pub["optionValuePrefix"], address % 1, address % 2)


def publisher_from_zip(path):
    """Publisher element and its prefixes from an exported solution."""
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.lower() == "solution.xml")
        root = ET.fromstring(z.read(name).decode("utf-8-sig"))
    pub = root.find("SolutionManifest/Publisher")
    if pub is None:
        raise ConfigError("%s: no publisher in solution.xml" % path)
    return (ET.tostring(pub, encoding="unicode"), pub.findtext("CustomizationPrefix"),
            int(pub.findtext("CustomizationOptionValuePrefix")), pub.findtext("UniqueName"))


# ---------------------------------------------------------------- views, forms, apps, roles, data

def stable_id(*parts):
    """Same names in, same GUID out, so a rebuild updates the component instead of adding a copy."""
    return str(uuid.uuid5(ID_NAMESPACE, "/".join(p.lower() for p in parts)))


def view_id(table, view):
    return view.get("id") or stable_id("view", table["schemaName"], view["name"])


def form_id(table, form):
    return form.get("id") or stable_id("form", table["schemaName"], form["name"])


def table_columns(table, cfg=None):
    """logical name -> (type, display name, column definition) for every column a view or form can use."""
    cols = {k: (t, d, {}) for k, (t, d) in SYSTEM_COLUMNS.items()}
    p = table["primaryName"]
    cols[p["schemaName"].lower()] = ("text", p.get("displayName", "Name"), dict(p, type="text"))
    for c in table.get("columns", []):
        cols[c["schemaName"].lower()] = (c["type"], c.get("displayName", c["schemaName"]), c)
    return cols


def option_value(table, column, label, cfg):
    """A choice label (or number) as the stored value."""
    kind, _, col = table_columns(table)[column.lower()]
    if isinstance(label, (int, float)) and not isinstance(label, bool):
        return int(label)
    if kind == "choice":
        return cfg["choice_values"][col["choice"]][label]
    if kind == "localchoice":
        return cfg["option_base"] + col["options"].index(label)
    if kind == "bool":
        return 1 if label in (True, "true", "True", "Yes", 1) else 0
    if kind == "state":
        return {"active": 0, "inactive": 1}[str(label).lower()]
    if kind == "status":
        return {"active": 1, "inactive": 2}[str(label).lower()]
    return label


def view_xml(table, view, cfg):
    low = table["schemaName"].lower()
    pk = low + "id"
    primary = table["primaryName"]["schemaName"].lower()
    cols = table_columns(table)
    cells, attrs = [], []
    for c in view.get("columns") or [primary]:
        name, width = (c, None) if isinstance(c, str) else (c["column"], c.get("width"))
        name = name.lower()
        kind = cols[name][0]
        width = width or (300 if name == primary else 125 if kind in ("datetime", "date") else
                          100 if kind in ("int", "decimal", "bool") else 150)
        cells.append('<cell name="%s" width="%d" />' % (name, width))
        attrs.append('<attribute name="%s" />' % name)
    order = view.get("sort") or [{"column": primary}]
    orders = "".join('<order attribute="%s" descending="%s" />' % (o["column"].lower(), "true" if o.get("descending") else "false")
                     for o in order)
    conditions = []
    if view.get("activeOnly", True):
        conditions.append('<condition attribute="statecode" operator="eq" value="0" />')
    for f in view.get("filter", []):
        col, op = f["column"].lower(), f.get("operator", "eq")
        if op in NO_VALUE:
            conditions.append('<condition attribute="%s" operator="%s" />' % (col, op))
        elif op in ("in", "not-in"):
            values = "".join("<value>%s</value>" % escape(str(option_value(table, col, v, cfg))) for v in f["value"])
            conditions.append('<condition attribute="%s" operator="%s">%s</condition>' % (col, op, values))
        else:
            conditions.append('<condition attribute="%s" operator="%s" value=%s />' % (
                col, op, q(str(option_value(table, col, f["value"], cfg)))))
    filt = '<filter type="and">%s</filter>' % "".join(conditions) if conditions else ""
    lang = cfg["language"]
    return ("<savedquery><IsCustomizable>1</IsCustomizable><CanBeDeleted>1</CanBeDeleted><isquickfindquery>0</isquickfindquery>"
            "<isprivate>0</isprivate><isdefault>0</isdefault><savedqueryid>{%s}</savedqueryid>"
            '<layoutxml><grid name="resultset" jump="%s" select="1" icon="1" preview="1"><row name="result" id="%s">%s</row></grid></layoutxml>'
            '<querytype>0</querytype><fetchxml><fetch version="1.0" mapping="logical"><entity name="%s"><attribute name="%s" />%s%s%s</entity></fetch></fetchxml>'
            "<IntroducedVersion>%s</IntroducedVersion><LocalizedNames><LocalizedName description=%s languagecode=\"%d\" /></LocalizedNames>"
            "%s</savedquery>") % (
        view_id(table, view), primary, pk, "".join(cells), low, pk, "".join(attrs), orders, filt, cfg["version"],
        q(view["name"]), lang,
        names_block("Descriptions", view["description"], lang) if view.get("description") else "")


def form_xml(table, form, cfg):
    lang = cfg["language"]
    fid = form_id(table, form)
    cols = table_columns(table)
    tabs = form.get("tabs") or [{"name": "General", "sections": form.get("sections", [])}]
    tab_xml = []
    for ti, tab in enumerate(tabs):
        sections = []
        for si, sec in enumerate(tab.get("sections", [])):
            rows = []
            if "subgrid" in sec:
                g = sec["subgrid"]
                child = cfg["tables"][g["table"].lower()]
                lookup = g.get("lookup") or next(c["schemaName"] for c in child.get("columns", [])
                                                 if c["type"] == "lookup" and c["target"].lower() == table["schemaName"].lower())
                lcol = next(c for c in child["columns"] if c["schemaName"].lower() == lookup.lower())
                view = next(v for v in child.get("views", []) if v["name"] == g["view"]) if g.get("view") else None
                vid = view_id(child, view) if view else g["viewId"]
                n = int(g.get("rows", 8))
                rows.append(('<row><cell id="{%s}" rowspan="%d" colspan="1" auto="false" showlabel="true" locklevel="0">'
                             '<labels><label description=%s languagecode="%d" /></labels>'
                             '<control indicationOfSubgrid="true" id="%s" classid="{%s}" uniqueid="{%s}"><parameters>'
                             "<RecordsPerPage>%d</RecordsPerPage><AutoExpand>Fixed</AutoExpand><EnableQuickFind>true</EnableQuickFind>"
                             "<EnableViewPicker>false</EnableViewPicker><EnableChartPicker>false</EnableChartPicker><ChartGridMode>All</ChartGridMode>"
                             "<TargetEntityType>%s</TargetEntityType><ViewId>{%s}</ViewId><ViewIds>{%s}</ViewIds>"
                             "<RelationshipName>%s</RelationshipName></parameters></control></cell></row>") % (
                    stable_id("cell", fid, str(ti), str(si), "grid"), n, q(sec.get("name", g["table"])), lang,
                    g.get("id", "grid_" + re.sub(r"\W", "", sec.get("name", "lines")).lower()), CONTROL["subgrid"],
                    stable_id("grid", fid, str(ti), str(si)), n, child["schemaName"].lower(), vid, vid, lookup_name(child, lcol)))
                rows.extend(["<row />"] * (n - 1))
            for fi, f in enumerate(sec.get("fields", [])):
                name, label, read_only = (f, None, False) if isinstance(f, str) else (f["column"], f.get("label"), f.get("readOnly", False))
                name = name.lower()
                kind, disp, col = cols[name]
                key = col.get("format", "text") if kind == "text" else kind
                rows.append(('<row><cell id="{%s}" showlabel="true" locklevel="0"><labels><label description=%s languagecode="%d" /></labels>'
                             '<control id="%s" classid="{%s}" datafieldname="%s" disabled="%s" /></cell></row>') % (
                    stable_id("cell", fid, str(ti), str(si), name), q(label or disp), lang, name, CONTROL[key], name,
                    "true" if read_only else "false"))
            sections.append(('<section showlabel="%s" showbar="false" IsUserDefined="0" id="{%s}"><labels><label description=%s languagecode="%d" /></labels>'
                             "<rows>%s</rows></section>") % ("true" if sec.get("showLabel", True) else "false",
                                                             stable_id("section", fid, str(ti), str(si)), q(sec.get("name", "Section")), lang, "".join(rows)))
        tab_xml.append(('<tab verticallayout="true" id="{%s}" IsUserDefined="1"><labels><label description=%s languagecode="%d" /></labels>'
                        '<columns><column width="100%%"><sections>%s</sections></column></columns></tab>') % (
            stable_id("tab", fid, str(ti)), q(tab.get("name", "General")), lang, "".join(sections)))
    return ("<systemform><formid>{%s}</formid><IntroducedVersion>%s</IntroducedVersion><FormPresentation>1</FormPresentation>"
            "<FormActivationState>1</FormActivationState><form><tabs>%s</tabs></form><IsCustomizable>1</IsCustomizable>"
            "<CanBeDeleted>1</CanBeDeleted><LocalizedNames><LocalizedName description=%s languagecode=\"%d\" /></LocalizedNames>%s</systemform>") % (
        fid, cfg["version"], "".join(tab_xml), q(form["name"]), lang,
        names_block("Descriptions", form.get("description", ""), lang))


def role_id(role):
    return role.get("id") or stable_id("role", role["name"])


def role_xml(role, cfg):
    level = LEVELS[role.get("level", "organization").lower()]
    privs = []
    for table, access in role.get("tables", {}).items():
        schema = cfg["tables"][table.lower()]["schemaName"] if table.lower() in cfg["tables"] else table
        for p in (ACCESS[access] if isinstance(access, str) else access):
            privs.append('<RolePrivilege name="prv%s%s" level="%s" />' % (p, schema, level))
    for p in role.get("privileges", []):
        privs.append('<RolePrivilege name="%s" level="%s" />' % (p, level))
    # No isinherited attribute: Dataverse ignores it in unmanaged imports and logs warning 0x80048017 for it.
    return '<Role id="{%s}" name=%s><IsCustomizable>1</IsCustomizable><RolePrivileges>%s</RolePrivileges></Role>' % (
        role_id(role), q(role["name"]), "".join(privs))


def app_xml(app, cfg):
    lang, name = cfg["language"], app["uniqueName"]
    tables = []
    for area in app.get("areas", []):
        for group in area.get("groups", []):
            tables += [t for t in group.get("tables", []) if t.lower() not in [x.lower() for x in tables]]
    comps = ['<AppModuleComponent type="1" schemaName="%s" />' % t.lower() for t in tables]
    for t in tables:
        tdef = cfg["tables"].get(t.lower())
        if not tdef or app.get("allViews"):
            continue
        comps += ['<AppModuleComponent type="26" id="{%s}" />' % view_id(tdef, v) for v in tdef.get("views", [])]
        comps += ['<AppModuleComponent type="60" id="{%s}" />' % form_id(tdef, f) for f in tdef.get("forms", [])]
    comps.append('<AppModuleComponent type="62" schemaName="%s" />' % name)
    roles = "".join('<Role id="{%s}" />' % role_id(cfg["roles"][r.lower()]) for r in app.get("roles", []))
    module = ("<AppModule><UniqueName>%s</UniqueName><IntroducedVersion>%s</IntroducedVersion><WebResourceId>%s</WebResourceId>"
              "<OptimizedFor></OptimizedFor><statecode>0</statecode><statuscode>1</statuscode><FormFactor>1</FormFactor>"
              "<ClientType>4</ClientType><NavigationType>0</NavigationType><AppModuleComponents>%s</AppModuleComponents>"
              "<AppModuleRoleMaps>%s</AppModuleRoleMaps><LocalizedNames><LocalizedName description=%s languagecode=\"%d\" /></LocalizedNames>"
              "%s</AppModule>") % (name, cfg["version"], app.get("iconWebResourceId", DEFAULT_APP_ICON), "".join(comps), roles,
                                    q(app.get("displayName", name)), lang,
                                    names_block("Descriptions", app["description"], lang) if app.get("description") else "")
    client = 'Client="All,Outlook,OutlookLaptopClient,OutlookWorkstationClient,Web" AvailableOffline="true" PassParams="false" Sku="All,OnPremise,Live,SPLA" IntroducedVersion="7.0.0.0"'
    title = lambda text: '<Titles><Title LCID="%d" Title=%s /></Titles>' % (lang, q(text))
    areas = []
    for ai, area in enumerate(app.get("areas", [])):
        groups = []
        for gi, group in enumerate(area.get("groups", [])):
            subs = "".join('<SubArea Id="sub_%d_%d_%d" Entity="%s" %s />' % (ai, gi, si, t.lower(), client)
                           for si, t in enumerate(group.get("tables", [])))
            groups.append('<Group Id="grp_%d_%d" IsProfile="false" IntroducedVersion="7.0.0.0">%s%s</Group>' % (
                ai, gi, title(group["name"]), subs))
        areas.append('<Area Id="area_%d" ShowGroups="true" IntroducedVersion="7.0.0.0">%s%s</Area>' % (ai, title(area["name"]), "".join(groups)))
    sitemap = ("<AppModuleSiteMap><SiteMapUniqueName>%s</SiteMapUniqueName><EnableCollapsibleGroups>False</EnableCollapsibleGroups>"
               "<ShowHome>False</ShowHome><ShowPinned>True</ShowPinned><ShowRecents>True</ShowRecents>"
               '<SiteMap IntroducedVersion="7.0.0.0">%s</SiteMap><LocalizedNames><LocalizedName description=%s languagecode="%d" /></LocalizedNames>'
               "</AppModuleSiteMap>") % (name, "".join(areas), q(app.get("displayName", name)), lang)
    return module, sitemap


def data_files(cfg_json, cfg):
    """Configuration Migration package (data.xml, data_schema.xml) for the rows in "data"."""
    ids = {}
    for block in cfg_json.get("data", []):
        t = cfg["tables"][block["table"].lower()]
        primary = t["primaryName"]["schemaName"].lower()
        for row in block["rows"]:
            ids[(t["schemaName"].lower(), str(row[primary] if primary in row else row.get(t["primaryName"]["schemaName"])))] = (
                row.get("id") or stable_id("row", t["schemaName"], str(row.get(primary, row.get(t["primaryName"]["schemaName"])))))
    schema_parts, data_parts = [], []
    for block in cfg_json.get("data", []):
        t = cfg["tables"][block["table"].lower()]
        low, cols = t["schemaName"].lower(), table_columns(t)
        primary = t["primaryName"]["schemaName"].lower()
        used = []
        for row in block["rows"]:
            used += [k.lower() for k in row if k.lower() not in used and k != "id"]
        fields = ['<field displayname=%s name="%sid" type="guid" primaryKey="true" />' % (q(t["displayName"]), low)]
        for c in used:
            kind, disp, col = cols[c]
            extra = ' lookupType="%s"' % col["target"].lower() if kind == "lookup" else ""
            fields.append('<field displayname=%s name="%s" type="%s"%s customfield="true" />' % (q(disp), c, CMT_TYPES[kind], extra))
        schema_parts.append(('<entity name="%s" displayname=%s primaryidfield="%sid" primarynamefield="%s" disableplugins="false">'
                             "<fields>%s</fields><relationships /></entity>") % (low, q(t["displayName"]), low, primary, "".join(fields)))
        records = []
        for row in block["rows"]:
            rid = ids[(low, str(row.get(primary, row.get(t["primaryName"]["schemaName"]))))]
            fs = ['<field name="%sid" value="%s" />' % (low, rid)]
            for k, v in row.items():
                if k == "id":
                    continue
                kind, _, col = cols[k.lower()]
                if kind == "lookup":
                    target = col["target"].lower()
                    fs.append('<field name="%s" value="%s" lookupentity="%s" lookupentityname=%s />' % (
                        k.lower(), ids[(target, str(v))], target, q(str(v))))
                    continue
                if kind in ("choice", "localchoice"):
                    v = option_value(t, k, v, cfg)
                elif kind == "bool":
                    v = "True" if v in (True, "true", "True", "Yes", 1) else "False"
                fs.append('<field name="%s" value=%s />' % (k.lower(), q(str(v))))
            records.append('<record id="%s">%s</record>' % (rid, "".join(fs)))
        data_parts.append('<entity name="%s" displayname=%s><records>%s</records><m2mrelationships /></entity>' % (
            low, q(t["displayName"]), "".join(records)))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
    return {
        "data_schema.xml": pretty("<entities>%s</entities>" % "".join(schema_parts), False),
        # written as is: a re-parse would drop the namespace declarations a real export carries
        "data.xml": ('<?xml version="1.0" encoding="utf-8"?>\n<entities xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="%s" '
                     'timestamp="%s">%s</entities>' % (XSI, stamp, "".join(data_parts))).encode("utf-8"),
        "[Content_Types].xml": ('<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                                'content-types"><Default Extension="xml" ContentType="application/octet-stream" /></Types>').encode("utf-8")}


# ---------------------------------------------------------------- checks

def check(cfg_json, prefix):
    errors = []
    seen = set()

    def named(kind, name):
        if not name:
            errors.append("%s without a name" % kind)
            return
        if not name.lower().startswith(prefix.lower() + "_"):
            errors.append("%s %s doesn't start with the publisher prefix %s_" % (kind, name, prefix))
        if name.lower() in seen and kind != "column":
            errors.append("%s %s is used twice" % (kind, name))
        seen.add(name.lower())

    choices = {c.get("name") for c in cfg_json.get("choices", [])}
    for c in cfg_json.get("choices", []):
        named("choice", c.get("name"))
        if not c.get("options"):
            errors.append("choice %s has no options" % c.get("name"))
    for v in cfg_json.get("environmentVariables", []):
        named("environment variable", v.get("schemaName"))
        if v.get("type", "string").lower() not in ENV_TYPES:
            errors.append("environment variable %s: type must be one of %s" % (v.get("schemaName"), ", ".join(ENV_TYPES)))
    tables = cfg_json.get("tables", [])
    if not tables:
        errors.append("no tables")
    table_names = {t.get("schemaName") for t in tables}
    for t in tables:
        named("table", t.get("schemaName"))
        if not t.get("displayName"):
            errors.append("table %s has no displayName" % t.get("schemaName"))
        if not t.get("primaryName", {}).get("schemaName"):
            errors.append("table %s has no primaryName.schemaName" % t.get("schemaName"))
        cols = [t.get("primaryName", {})] + t.get("columns", [])
        col_names = [c.get("schemaName", "").lower() for c in cols]
        for dup in {n for n in col_names if col_names.count(n) > 1}:
            errors.append("table %s: column %s is used twice" % (t.get("schemaName"), dup))
        for c in t.get("columns", []):
            where = "%s.%s" % (t.get("schemaName"), c.get("schemaName"))
            named("column", c.get("schemaName"))
            if c.get("type") not in COLUMN_TYPES:
                errors.append("%s: type must be one of %s" % (where, ", ".join(COLUMN_TYPES)))
            if c.get("type") == "choice" and c.get("choice") not in choices:
                errors.append("%s: choice %r isn't in \"choices\"" % (where, c.get("choice")))
            if c.get("type") == "text" and c.get("format", "text") not in ("text", "email", "url", "phone", "textarea"):
                errors.append("%s: format must be text, email, url, phone or textarea" % where)
            if c.get("type") in ("datetime", "date") and c.get("behavior", "userlocal").lower() not in (
                    "userlocal", "dateonly", "timezoneindependent"):
                errors.append("%s: behavior must be userlocal, dateonly or timezoneindependent" % where)
            if c.get("type") == "localchoice" and not c.get("options"):
                errors.append("%s: localchoice needs options" % where)
            if c.get("type") in ("choice", "localchoice") and "default" in c:
                opts = c.get("options") if c["type"] == "localchoice" else next(
                    (x.get("options", []) for x in cfg_json.get("choices", []) if x.get("name") == c.get("choice")), [])
                if c["default"] not in opts:
                    errors.append("%s: default %r isn't one of its options" % (where, c["default"]))
            if c.get("type") == "lookup":
                if not c.get("target"):
                    errors.append("%s: lookup needs a target" % where)
                elif c["target"] not in table_names:
                    print("note: %s points at %s, which isn't in this file; it must already exist, and target must "
                          "be its schema name (for example Account)" % (where, c["target"]), file=sys.stderr)
                if c.get("onDelete", "RemoveLink") not in ("Cascade", "RemoveLink", "Restrict"):
                    errors.append("%s: onDelete must be Cascade, RemoveLink or Restrict" % where)
    if not errors:
        errors += check_experience(cfg_json, prefix)
    return errors


def check_experience(cfg_json, prefix):
    """Views, forms, apps, roles and data rows."""
    errors = []
    tables = {t["schemaName"].lower(): t for t in cfg_json.get("tables", [])}
    choices = {c["name"]: c["options"] for c in cfg_json.get("choices", [])}

    def label_ok(t, col, value, where):
        kind, _, cdef = table_columns(t)[col]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return
        opts = choices.get(cdef.get("choice")) if kind == "choice" else cdef.get("options") if kind == "localchoice" else None
        if kind == "state":
            opts = ["Active", "Inactive"]
        if kind == "status":
            opts = ["Active", "Inactive"]
        if opts is not None and str(value) not in opts and str(value).capitalize() not in opts:
            errors.append("%s: %r isn't one of %s" % (where, value, ", ".join(opts)))

    for t in tables.values():
        cols = table_columns(t)
        names = [v.get("name") for v in t.get("views", [])]
        for dup in {n for n in names if names.count(n) > 1}:
            errors.append("%s: view %r is used twice" % (t["schemaName"], dup))
        for v in t.get("views", []):
            where = "%s view %r" % (t["schemaName"], v.get("name"))
            if not v.get("name"):
                errors.append("%s: a view has no name" % t["schemaName"])
            for c in v.get("columns", []):
                n = (c if isinstance(c, str) else c.get("column", "")).lower()
                if n not in cols:
                    errors.append("%s: column %s isn't in the table" % (where, n))
                elif cols[n][0] == "file":
                    errors.append("%s: file column %s can't be shown in a view" % (where, n))
            for o in v.get("sort", []):
                if o.get("column", "").lower() not in cols:
                    errors.append("%s: sort column %s isn't in the table" % (where, o.get("column")))
            for f in v.get("filter", []):
                n, op = f.get("column", "").lower(), f.get("operator", "eq")
                if n not in cols:
                    errors.append("%s: filter column %s isn't in the table" % (where, n))
                    continue
                if op not in OPERATORS:
                    errors.append("%s: operator %r isn't supported (%s)" % (where, op, ", ".join(sorted(OPERATORS))))
                elif op not in NO_VALUE and "value" not in f:
                    errors.append("%s: filter on %s needs a value" % (where, n))
                elif op not in NO_VALUE:
                    for val in (f["value"] if op in ("in", "not-in") else [f["value"]]):
                        label_ok(t, n, val, where)
        fnames = [f.get("name") for f in t.get("forms", [])]
        for dup in {n for n in fnames if fnames.count(n) > 1}:
            errors.append("%s: form %r is used twice" % (t["schemaName"], dup))
        for form in t.get("forms", []):
            where = "%s form %r" % (t["schemaName"], form.get("name"))
            for tab in form.get("tabs") or [{"sections": form.get("sections", [])}]:
                for sec in tab.get("sections", []):
                    for f in sec.get("fields", []):
                        n = (f if isinstance(f, str) else f.get("column", "")).lower()
                        if n not in cols:
                            errors.append("%s: field %s isn't in the table" % (where, n))
                        elif cols[n][0] == "file":
                            errors.append("%s: file column %s can't go on a form yet (add it in the form designer)" % (where, n))
                    g = sec.get("subgrid")
                    if g:
                        child = tables.get(g.get("table", "").lower())
                        if not child:
                            errors.append("%s: subgrid table %s isn't in this file" % (where, g.get("table")))
                            continue
                        lookups = [c for c in child.get("columns", []) if c["type"] == "lookup"
                                   and c["target"].lower() == t["schemaName"].lower()
                                   and (not g.get("lookup") or c["schemaName"].lower() == g["lookup"].lower())]
                        if not lookups:
                            errors.append("%s: %s has no lookup to %s" % (where, child["schemaName"], t["schemaName"]))
                        elif len(lookups) > 1 and not g.get("lookup"):
                            errors.append("%s: %s has several lookups to %s; name one with \"lookup\"" % (where, child["schemaName"], t["schemaName"]))
                        if not g.get("view") and not g.get("viewId"):
                            errors.append("%s: subgrid needs a \"view\" of %s" % (where, child["schemaName"]))
                        elif g.get("view") and g["view"] not in [v["name"] for v in child.get("views", [])]:
                            errors.append("%s: %s has no view %r" % (where, child["schemaName"], g["view"]))

    role_names = [r.get("name", "") for r in cfg_json.get("roles", [])]
    for dup in {n for n in role_names if role_names.count(n) > 1}:
        errors.append("role %r is used twice" % dup)
    for r in cfg_json.get("roles", []):
        where = "role %r" % r.get("name")
        if r.get("level", "organization").lower() not in LEVELS:
            errors.append("%s: level must be one of %s" % (where, ", ".join(LEVELS)))
        for table, access in r.get("tables", {}).items():
            if isinstance(access, str) and access not in ACCESS:
                errors.append("%s: access for %s must be read, write, full or a list of privileges" % (where, table))
            if isinstance(access, list):
                for a in access:
                    if a not in ACCESS["full"]:
                        errors.append("%s: %s isn't a table privilege (%s)" % (where, a, ", ".join(ACCESS["full"])))
            if table.lower() not in tables:
                print("note: %s gives access to %s, which isn't in this file; its schema name must match exactly" % (where, table), file=sys.stderr)

    for a in cfg_json.get("apps", []):
        where = "app %r" % a.get("uniqueName")
        if not a.get("uniqueName", "").lower().startswith(prefix.lower() + "_"):
            errors.append("%s: uniqueName must start with %s_" % (where, prefix))
        for r in a.get("roles", []):
            if r not in role_names:
                errors.append("%s: role %r isn't in \"roles\"" % (where, r))
        for area in a.get("areas", []):
            for group in area.get("groups", []):
                for t in group.get("tables", []):
                    if t.lower() not in tables:
                        print("note: %s shows %s, which isn't in this file; it must already exist" % (where, t), file=sys.stderr)

    keys = {}
    for block in cfg_json.get("data", []):
        t = tables.get(block.get("table", "").lower())
        if not t:
            errors.append("data: table %s isn't in this file" % block.get("table"))
            continue
        primary = t["primaryName"]["schemaName"]
        keys[t["schemaName"].lower()] = {str(r.get(primary, r.get(primary.lower()))) for r in block.get("rows", [])}
    for block in cfg_json.get("data", []):
        t = tables.get(block.get("table", "").lower())
        if not t:
            continue
        cols = table_columns(t)
        primary = t["primaryName"]["schemaName"]
        seen_rows = set()
        for i, row in enumerate(block.get("rows", []), start=1):
            where = "data %s row %d" % (t["schemaName"], i)
            key = row.get(primary, row.get(primary.lower()))
            if key is None:
                errors.append("%s: needs %s (the primary name identifies the row)" % (where, primary))
            elif key in seen_rows:
                errors.append("%s: %s %r is used twice" % (where, primary, key))
            seen_rows.add(key)
            for k, v in row.items():
                if k == "id":
                    continue
                if k.lower() not in cols or k.lower() in SYSTEM_COLUMNS:
                    errors.append("%s: column %s isn't a column you can load" % (where, k))
                    continue
                kind, _, cdef = cols[k.lower()]
                if kind == "file":
                    errors.append("%s: file columns can't be loaded as data" % where)
                elif kind == "lookup" and str(v) not in keys.get(cdef["target"].lower(), set()):
                    errors.append("%s: %s points at %r, which isn't a row in the data for %s" % (where, k, v, cdef["target"]))
                elif kind in ("choice", "localchoice"):
                    label_ok(t, k.lower(), v, where)
    return errors


# ---------------------------------------------------------------- build

def build(cfg_json, args):
    sol = cfg_json["solution"]
    if args.publisher_from:
        pub_xml, prefix, opt_prefix, pub_name = publisher_from_zip(args.publisher_from)
    else:
        pub = cfg_json.get("publisher") or {}
        for key in ("uniqueName", "prefix", "optionValuePrefix"):
            if key not in pub:
                raise ConfigError('publisher.%s is missing (or pass --publisher-from an exported solution)' % key)
        prefix, opt_prefix, pub_name = pub["prefix"], int(pub["optionValuePrefix"]), pub["uniqueName"]
        if not 10000 <= opt_prefix <= 99999:
            raise ConfigError("publisher.optionValuePrefix must be between 10000 and 99999")
        pub_xml = None
    errors = check(cfg_json, prefix)
    if errors:
        raise ConfigError("\n".join(errors))

    lang = int(cfg_json.get("language", 1033))
    version = sol.get("version", "1.0.0.0")
    if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", version):
        raise ConfigError("solution.version must look like 1.0.0.0")
    cfg = {"language": lang, "version": version, "option_base": opt_prefix * 10000,
           "template": re.sub(r"^<!--.*?-->\s*", "", open(TEMPLATE, encoding="utf-8").read(), flags=re.S),
           "choice_values": {c["name"]: {o: opt_prefix * 10000 + i for i, o in enumerate(c["options"])}
                             for c in cfg_json.get("choices", [])}}
    if pub_xml is None:
        pub_xml = publisher_xml(cfg_json["publisher"], lang)

    tables = cfg_json["tables"]
    cfg["tables"] = {t["schemaName"].lower(): t for t in tables}
    cfg["roles"] = {r["name"].lower(): r for r in cfg_json.get("roles", [])}
    entities, relationships = [], []
    for t in tables:
        entities.append(table_xml(t, cfg))
        relationships += system_relationships(t["schemaName"], version, lang)
        for c in t.get("columns", []):
            if c["type"] == "lookup":
                relationships.append(relationship_xml(lookup_name(t, c), t["schemaName"], c["target"], c["schemaName"],
                                                      "", version, lang, c.get("onDelete", "RemoveLink"), roles=True))
    apps = [app_xml(a, cfg) for a in cfg_json.get("apps", [])]
    customizations = (
        '<ImportExportXml xmlns:xsi="%s" %s><Entities>%s</Entities><Roles>%s</Roles><Workflows /><FieldSecurityProfiles />'
        "<Templates /><EntityMaps /><EntityRelationships>%s</EntityRelationships><OrganizationSettings />"
        "<optionsets>%s</optionsets><CustomControls /><AppModuleSiteMaps>%s</AppModuleSiteMaps><AppModules>%s</AppModules>"
        "<EntityDataProviders /><Languages><Language>%d</Language></Languages></ImportExportXml>") % (
        XSI, ORG, "".join(entities), "".join(role_xml(r, cfg) for r in cfg_json.get("roles", [])), "".join(relationships),
        "".join(global_choice_xml(c, cfg) for c in cfg_json.get("choices", [])),
        "".join(sm for _, sm in apps), "".join(m for m, _ in apps), lang)

    roots = "".join('<RootComponent type="1" schemaName="%s" behavior="0" />' % t["schemaName"].lower() for t in tables)
    roots += "".join('<RootComponent type="9" schemaName="%s" behavior="0" />' % c["name"] for c in cfg_json.get("choices", []))
    roots += "".join('<RootComponent type="380" schemaName="%s" behavior="0" />' % v["schemaName"]
                     for v in cfg_json.get("environmentVariables", []))
    roots += "".join('<RootComponent type="20" id="{%s}" behavior="0" />' % role_id(r) for r in cfg_json.get("roles", []))
    roots += "".join('<RootComponent type="62" schemaName="%s" behavior="0" /><RootComponent type="80" schemaName="%s" behavior="0" />'
                     % (a["uniqueName"], a["uniqueName"]) for a in cfg_json.get("apps", []))
    solution = (
        '<ImportExportXml xmlns:xsi="%s" version="9.2.0.0" SolutionPackageVersion="9.2" languagecode="%d" generatedBy="CrmLive" %s>'
        "<SolutionManifest><UniqueName>%s</UniqueName><LocalizedNames><LocalizedName description=%s languagecode=\"%d\" /></LocalizedNames>"
        "<Descriptions>%s</Descriptions><Version>%s</Version><Managed>0</Managed>%s"
        "<RootComponents>%s</RootComponents><MissingDependencies /></SolutionManifest></ImportExportXml>") % (
        XSI, lang, ORG, sol["uniqueName"], q(sol.get("displayName", sol["uniqueName"])), lang,
        '<Description description=%s languagecode="%d" />' % (q(sol["description"]), lang) if sol.get("description") else "",
        version, pub_xml, roots)

    files = {"solution.xml": pretty(solution, True), "customizations.xml": pretty(customizations, False),
             "[Content_Types].xml": ('<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/'
                                     'package/2006/content-types"><Default Extension="xml" ContentType="application/octet-stream" />'
                                     "</Types>").encode("utf-8")}
    for v in cfg_json.get("environmentVariables", []):
        files["environmentvariabledefinitions/%s/environmentvariabledefinition.xml" % v["schemaName"]] = pretty(env_var_xml(v, cfg), False)
    data = data_files(cfg_json, cfg) if cfg_json.get("data") else None
    return files, pub_name, data


def pretty(xml, declaration):
    root = ET.fromstring(xml)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=declaration)


def summary(cfg_json):
    lines = []
    for t in cfg_json.get("tables", []):
        cols = ", ".join("%s (%s)" % (c["schemaName"], c["type"]) for c in t.get("columns", []))
        lines.append("  %s  %s; primary name %s; %s" % (t["schemaName"], t.get("displayName", ""),
                                                        t.get("primaryName", {}).get("schemaName"), cols or "no other columns"))
    for c in cfg_json.get("choices", []):
        lines.append("  choice %s: %s" % (c["name"], ", ".join(c.get("options", []))))
    for v in cfg_json.get("environmentVariables", []):
        lines.append("  environment variable %s (%s)" % (v["schemaName"], v.get("type", "string")))
    for t in cfg_json.get("tables", []):
        if t.get("views") or t.get("forms"):
            lines.append("  %s: views %s; forms %s" % (t["schemaName"], ", ".join(v["name"] for v in t.get("views", [])) or "none",
                                                     ", ".join(f["name"] for f in t.get("forms", [])) or "none"))
    for r in cfg_json.get("roles", []):
        lines.append("  role %s: %s" % (r["name"], ", ".join("%s %s" % (k, v if isinstance(v, str) else "/".join(v))
                                                            for k, v in r.get("tables", {}).items())))
    for a in cfg_json.get("apps", []):
        lines.append("  app %s (%s): %s" % (a["uniqueName"], a.get("displayName", ""), "; ".join(
            "%s > %s" % (ar["name"], ", ".join(g["name"] for g in ar.get("groups", []))) for ar in a.get("areas", []))))
    for d in cfg_json.get("data", []):
        lines.append("  data %s: %d rows" % (d["table"], len(d.get("rows", []))))
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Build an unmanaged Dataverse solution (.zip) of tables from a JSON file.")
    p.add_argument("config", help="The solution JSON file (see example-solution.json)")
    p.add_argument("-o", "--output", help="Zip to write (default: <UniqueName>_<version>_unmanaged.zip next to the JSON file)")
    p.add_argument("--publisher-from", metavar="ZIP", help="Take the publisher from an exported solution zip instead of the JSON")
    p.add_argument("--keep-folder", metavar="DIR", help="Also write the unpacked files to this folder")
    p.add_argument("--data-output", help="Data zip to write when the file has \"data\" (default: <UniqueName>_<version>_data.zip next to the zip)")
    p.add_argument("--dry-run", action="store_true", help="Check the JSON and list what would be built; write nothing")
    args = p.parse_args()
    try:
        with open(args.config, encoding="utf-8-sig") as f:
            cfg_json = json.load(f)
        if "solution" not in cfg_json or "uniqueName" not in cfg_json["solution"]:
            raise ConfigError("solution.uniqueName is missing")
        files, pub_name, data_pkg = build(cfg_json, args)
    except (ConfigError, json.JSONDecodeError, OSError, KeyError, zipfile.BadZipFile) as err:
        print("error: %s" % err, file=sys.stderr)
        return 1
    sol = cfg_json["solution"]
    print("%s %s (publisher %s): %d tables, %d choices, %d environment variables" % (
        sol["uniqueName"], sol.get("version", "1.0.0.0"), pub_name, len(cfg_json["tables"]),
        len(cfg_json.get("choices", [])), len(cfg_json.get("environmentVariables", []))))
    print(summary(cfg_json))
    if args.dry_run:
        print("dry run: nothing written")
        return 0
    out = args.output or os.path.join(os.path.dirname(os.path.abspath(args.config)), "%s_%s_unmanaged.zip" % (
        sol["uniqueName"], sol.get("version", "1.0.0.0").replace(".", "_")))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip", dir=os.path.dirname(os.path.abspath(out)))
    tmp.close()
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    shutil.move(tmp.name, out)
    print("wrote %s" % out)
    if data_pkg:
        data_out = args.data_output or os.path.join(os.path.dirname(os.path.abspath(out)), "%s_%s_data.zip" % (
            sol["uniqueName"], sol.get("version", "1.0.0.0").replace(".", "_")))
        with zipfile.ZipFile(data_out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, content in data_pkg.items():
                z.writestr(name, content)
        print("wrote %s (load it with: pac data import --data \"%s\")" % (data_out, data_out))
    if args.keep_folder:
        for name, data in files.items():
            path = os.path.join(args.keep_folder, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        print("wrote the unpacked files to %s" % args.keep_folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
