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
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "table-template.xml")
XSI = "http://www.w3.org/2001/XMLSchema-instance"
ORG = 'OrganizationVersion="9.2.0.0" OrganizationSchemaType="Full" CRMServerServiceabilityVersion="9.2.0.0"'
ENV_TYPES = {"string": 100000000, "number": 100000001, "boolean": 100000002, "json": 100000003}
COLUMN_TYPES = ("text", "memo", "int", "decimal", "bool", "choice", "localchoice", "datetime", "date", "file", "lookup")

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
    return xml.replace("<!--CUSTOM_ATTRIBUTES-->", "".join(column_xml(table, c, cfg) for c in columns))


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
    entities, relationships = [], []
    for t in tables:
        entities.append(table_xml(t, cfg))
        relationships += system_relationships(t["schemaName"], version, lang)
        for c in t.get("columns", []):
            if c["type"] == "lookup":
                relationships.append(relationship_xml(lookup_name(t, c), t["schemaName"], c["target"], c["schemaName"],
                                                      "", version, lang, c.get("onDelete", "RemoveLink"), roles=True))
    customizations = (
        '<ImportExportXml xmlns:xsi="%s" %s><Entities>%s</Entities><Roles /><Workflows /><FieldSecurityProfiles />'
        "<Templates /><EntityMaps /><EntityRelationships>%s</EntityRelationships><OrganizationSettings />"
        "<optionsets>%s</optionsets><CustomControls /><EntityDataProviders />"
        "<Languages><Language>%d</Language></Languages></ImportExportXml>") % (
        XSI, ORG, "".join(entities), "".join(relationships),
        "".join(global_choice_xml(c, cfg) for c in cfg_json.get("choices", [])), lang)

    roots = "".join('<RootComponent type="1" schemaName="%s" behavior="0" />' % t["schemaName"].lower() for t in tables)
    roots += "".join('<RootComponent type="9" schemaName="%s" behavior="0" />' % c["name"] for c in cfg_json.get("choices", []))
    roots += "".join('<RootComponent type="380" schemaName="%s" behavior="0" />' % v["schemaName"]
                     for v in cfg_json.get("environmentVariables", []))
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
    return files, pub_name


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
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Build an unmanaged Dataverse solution (.zip) of tables from a JSON file.")
    p.add_argument("config", help="The solution JSON file (see example-solution.json)")
    p.add_argument("-o", "--output", help="Zip to write (default: <UniqueName>_<version>_unmanaged.zip next to the JSON file)")
    p.add_argument("--publisher-from", metavar="ZIP", help="Take the publisher from an exported solution zip instead of the JSON")
    p.add_argument("--keep-folder", metavar="DIR", help="Also write the unpacked files to this folder")
    p.add_argument("--dry-run", action="store_true", help="Check the JSON and list what would be built; write nothing")
    args = p.parse_args()
    try:
        with open(args.config, encoding="utf-8-sig") as f:
            cfg_json = json.load(f)
        if "solution" not in cfg_json or "uniqueName" not in cfg_json["solution"]:
            raise ConfigError("solution.uniqueName is missing")
        files, pub_name = build(cfg_json, args)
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
