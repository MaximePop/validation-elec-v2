xquery version "4.0";

declare default element namespace "http://www.tei-c.org/ns/1.0";

declare namespace dts = "https://dtsapi.org/context/v1.0.json";
declare namespace dots = "https://github.com/dots-suite/dots";
declare namespace dct = "http://purl.org/dc/terms/";
declare namespace schema = "https://schema.org/";
declare namespace html = "http://www.w3.org/1999/xhtml";
declare namespace dcat = "http://www.w3.org/ns/dcat#";

declare variable $dirPath   := "/home/ppons/Documents/Work/elec/chroniqueslatines";
declare variable $projectId := "chroniqueslatines";
declare variable $baseUri   := "https://data.chartes.psl.eu/";
declare variable $coll := collection($dirPath);
declare variable $csvCollection := if (file:exists(concat($dirPath, "/metadata/collection.tsv"))) then csv:doc(concat($dirPath, "/metadata/collection.tsv"), map{"header": true(), "separator": "	"});
declare variable $csvDocument := if (file:exists(concat($dirPath, "/metadata/document.tsv")) ) then (csv:doc(concat($dirPath, "/metadata/document.tsv"), map{"header": true(), "separator": "	"}));

declare function local:getCollectionMetadata() {
  let $title := exists($csvCollection/*:csv/*:record/*:title)
  let $author := exists($csvCollection/*:csv/*:record/*:creator)
  let $author_link := 
    ($csvCollection/*:csv/*:record/*:creator_wikidata_qid, $csvCollection/*:csv/*:record/*:creator_bnf_ark, $csvCollection/*:csv/*:record/*:creator_biblissima_ark, $csvCollection/*:csv/*:record/*:creator_idref_ppn)
  let $publisher := exists($csvCollection/*:csv/*:record/*:publisher)
  let $publisherLink := exists($csvCollection/*:csv/*:record/*:publisher_uri)
  let $date := exists($csvCollection/*:csv/*:record/*:issued)
  let $description := exists($csvCollection/*:csv/*:record/*:description)
  let $resourceIIIFManifest := exists($csvCollection/*:csv/*:record/*:resourceIIIFManifest)
  let $shortTitle      := exists($csvCollection/*:csv/*:record/*:short_title)  
  return
    (
      <dct:title scope="collection" source="./collection.tsv" value="title"/>,
      <dct:creator scope="collection" source="./collection.tsv" value="creator"/>,
      if ($publisher) then <dct:publisher scope="collection" source="./collection.tsv" value="publisher"/>,
      if ($date) then <dct:issued scope="collection" source="./collection.tsv" value="issued"/>,
      if ($description) then <dct:description scope="collection" source="./collection.tsv" value="description"/>,
      
      <schema:name scope="collection" source="./collection.tsv" value="title"/>,
      if ($author) then 
      <schema:author scope="collection" source="./collection.tsv" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:Person</dots:objectProperty>
        <dots:objectProperty name="@id" value="{head($author_link/name())}"/>
        <dots:objectProperty name="name" value="creator"/>
        {for $sameAs in $author_link/name()
        where $sameAs != head($author_link/name())
        group by $sameAs
        return <dots:objectProperty name="sameAs" value="{$sameAs}"/>}
      </schema:author>,
      if ($publisherLink) then 
      <schema:publisher scope="collection" source="./collection.tsv" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:Organization</dots:objectProperty>
        <dots:objectProperty name="@id" value="publisher_uri"/>
        <dots:objectProperty name="name" value="publisher"/>
      </schema:publisher>,
      if ($date) then <schema:datePublished scope="collection" source="./collection.tsv" value="issued"/>,
      if ($description) then <schema:description scope="collection" source="./collection.tsv" value="description"/>,
      if ($resourceIIIFManifest) then (
        <schema:associatedMedia scope="collection" source="./collection.tsv" type="object">
          <dots:objectProperty name="@type" resourceId="all">schema:MediaObject</dots:objectProperty>
          <dots:objectProperty name="encodingFormat" resourceId="all">application/ld+json;profile=http://iiif.io/api/presentation/3/context.json/html</dots:objectProperty>
          <dots:objectProperty name="contentUrl" value="resourceIIIFManifest"/>    
        </schema:associatedMedia>,
        <dots:resourceIIIFManifest scope="collection" source="./collection.tsv" value="resourceIIIFManifest"/>
      ),
      if ($shortTitle) then <dots:shortTitle scope="collection" source="./collection.tsv" value="short_title"/>,
      <dcat:accessURL scope="collection"  source="./collection.tsv" value="id" prefix="{concat($baseUri, 'api/dts/collection?id=')}"/>
    )
};


let $dctAuthor       := exists($coll/TEI/teiHeader/fileDesc/titleStmt/author)
let $SchemaAuthor    := exists($coll/TEI/teiHeader/fileDesc/titleStmt/author[@ref])
let $date            := exists($coll/TEI/teiHeader/profileDesc/creation/date[not(@type)])
let $isVersionOf     := exists($coll/TEI/teiHeader/fileDesc/titleStmt/title/@ref)
let $language        := exists($coll/TEI/teiHeader/profileDesc/langUsage/language/@ident)
let $contributor     := exists($coll/TEI/teiHeader/fileDesc/titleStmt/editor | $coll/TEI/teiHeader/fileDesc/titleStmt/principal)
let $editor          := exists($coll/TEI/teiHeader/fileDesc/titleStmt/editor[@ref] | $coll/TEI/teiHeader/fileDesc/titleStmt/principal[@ref])
let $msSource        := exists($coll/TEI/teiHeader/fileDesc/sourceDesc/msDesc)
let $biblioSource    := exists($coll/TEI/teiHeader/fileDesc/sourceDesc/bibl)
let $dctPublisher    := exists($coll/TEI/teiHeader/fileDesc/publicationStmt/publisher)
let $issued          := exists($coll/TEI/teiHeader/fileDesc/publicationStmt/date)
let $creditText      := exists($coll/TEI/teiHeader/fileDesc/notesStmt/note[@type="citation"])
let $coverage        := exists($coll/TEI/teiHeader/profileDesc/textClass/keywords/term[@type='temporalCoverage']/date) 
let $spatialCoverage := exists($coll/TEI/teiHeader/profileDesc/textClass/keywords/term[@type='spatialCoverage']/placeName) 
let $description     := exists($coll/TEI/teiHeader/encodingDesc/projectDesc/p)
let $license         := exists($coll/TEI/teiHeader/fileDesc/publicationStmt/availability/licence/@target)
let $rights          := exists($coll/TEI/teiHeader/fileDesc/publicationStmt/availability/licence[. != ""])
let $funder          := exists($coll/TEI/teiHeader/fileDesc/titleStmt/funder)
let $identifier      := exists($coll/TEI/teiHeader/fileDesc/publicationStmt/idno)
let $manifestIIIF    := exists($coll/TEI/teiHeader/fileDesc/sourceDesc/@facs)
let $shortTitle      := exists($coll/TEI/teiHeader/fileDesc/titleStmt/title[@type="short"])  
let $subjectOf       := exists($csvDocument/*:csv/*:record/*:subjectOf)
let $about           := exists($csvDocument/*:csv/*:record/*:about)


let $mapping :=
  <dots:metadataMap 
  xmlns:dots="https://github.com/dots-suite/dots" 
  xmlns:dts="https://dtsapi.org/context/v1.0.json" 
  xmlns:dct="http://purl.org/dc/terms/" 
  xmlns:schema="https://schema.org/" 
  xmlns:html="http://www.w3.org/1999/xhtml"
  xmlns:dcat="http://www.w3.org/ns/dcat#">
    <dots:mapping>
      {local:getCollectionMetadata()}
      
      
      <dct:title scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/title[1]"/>
      {
      if ($dctAuthor) then <dct:creator scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/author"/>,
      if ($date) then <dct:created scope="document" xpath="/TEI/teiHeader/profileDesc/creation/date[not(@type)]"/>,
      if ($isVersionOf) then <dct:isVersionOf scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/title/tokenize(@ref)" type="array"/>,
      if ($language) then <dct:language scope="document" xpath="/TEI/teiHeader/profileDesc/langUsage/language/tokenize(@ident)"/>,
      if ($contributor) then <dct:contributor scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/principal | /TEI/teiHeader/fileDesc/titleStmt/editor"/>,
      if ($msSource) then <dct:source scope="document" xpath="for $ms in /TEI/teiHeader/fileDesc/sourceDesc/msDesc/msIdentifier return concat($ms/settlement, ', ', $ms/repository, ', ', $ms/idno)"/>,
      if ($biblioSource) then <dct:source scope="document" xpath="/TEI/teiHeader/fileDesc/sourceDesc/bibl"/>,
      if ($dctPublisher) then <dct:publisher scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/publisher"/>,
      if ($issued) then <dct:issued scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/date[1]"/>,    
      if ($creditText) then <dct:bibliographicCitation scope="document" xpath="/TEI/teiHeader/fileDesc/notesStmt/note[@type='citation']"/>,
      if ($coverage) then <dct:coverage scope="document" xpath="/TEI/teiHeader/profileDesc/creation/date[@type='coverage']"/>,
      if ($description) then <dct:description scope="document" xpath="/TEI/teiHeader/encodingDesc/projectDesc/p"/>,
      if ($license) then <dct:license scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/availability/licence/@target"/> else <dct:license scope="document" resourceId="all">https://creativecommons.org/licenses/by-nc/3.0/fr/</dct:license>,
      if ($rights) then <dct:rights scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/availability/licence"/> else <dct:rights scope="document" resourceId="all">© École nationale des chartes – PSL (CC BY-NC 3.0)</dct:rights>,
      if ($identifier) then <dct:identifier scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/idno"/>,
      if ($subjectOf) then <dct:relation scope="document" source="./document.tsv" value="subjectOf" prefix="{concat($baseUri, 'elec/')}"/>,
      if ($about) then <dct:relation scope="document" source="./document.tsv" value="about" prefix="{concat($baseUri, 'elec/')}"/>
      }
        
      <schema:type scope="document" resourceId="all">Book</schema:type>
      <schema:name scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/title[1]"/>
      {
      if ($dctAuthor) then
      <schema:author scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/author[@ref]" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:Person</dots:objectProperty>
        <dots:objectProperty name="@id" xpath="let $refs := tokenize(@ref) return $refs[1]"/>
        <dots:objectProperty name="name" xpath="."/>
        <dots:objectProperty name="sameAs" xpath="subsequence(tokenize(@ref), 2)"/>
      </schema:author>,
      if ($date) then <schema:dateCreated scope="document" xpath="/TEI/teiHeader/profileDesc/creation/date[not(@type)]"/>,
      if ($isVersionOf) then 
      <schema:exampleOfWork scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/title" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:CreativeWork</dots:objectProperty>
        <dots:objectProperty name="@id" xpath="let $refs := tokenize(@ref) return $refs[1]"/>
        <dots:objectProperty name="name" xpath="."/>
        <dots:objectProperty name="sameAs" xpath="subsequence(tokenize(@ref), 2)"/>
      </schema:exampleOfWork>,
      if ($language) then <schema:inLanguage scope="document" xpath="/TEI/teiHeader/profileDesc/langUsage/language/tokenize(@ident)"/>,
      if ($editor) then 
      <schema:editor scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/editor | /TEI/teiHeader/fileDesc/titleStmt/principal" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:Person</dots:objectProperty>
        <dots:objectProperty name="@id" xpath="let $refs := tokenize(@ref) return $refs[1]"/>
        <dots:objectProperty name="name" xpath="."/>
        <dots:objectProperty name="sameAs" xpath="subsequence(tokenize(@ref), 2)"/>
      </schema:editor>,
      if ($msSource) then
      <schema:isBasedOn scope="document" xpath="/TEI/teiHeader/fileDesc/sourceDesc/msDesc" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:CreativeWork</dots:objectProperty>
        <dots:objectProperty name="@id" xpath="let $sources := tokenize(@source) return $sources[1]"/>
        <dots:objectProperty name="name" xpath="concat(./msIdentifier/settlement, ', ', ./msIdentifier/repository, ', ', ./msIdentifier/idno)"/>
        <dots:objectProperty name="sameAs" xpath="subsequence(tokenize(@source), 2)"/>
      </schema:isBasedOn>,
      if ($biblioSource) then
      <schema:isBasedOn scope="document" xpath="/TEI/teiHeader/fileDesc/sourceDesc/bibl" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:CreativeWork</dots:objectProperty>
        <dots:objectProperty name="@id" xpath="let $sources := tokenize(@source) return $sources[1]"/>
        <dots:objectProperty name="name" xpath="."/>
        <dots:objectProperty name="sameAs" xpath="subsequence(tokenize(@source), 2)"/>
      </schema:isBasedOn>,
      if ($dctPublisher) then 
      <schema:publisher scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/publisher" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:Organization</dots:objectProperty>
        <dots:objectProperty name="@id" xpath="./@ref"/>
        <dots:objectProperty name="name" xpath="."/>
      </schema:publisher>,
      if ($issued) then <schema:datePublished scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/date[1]"/>,
      if ($creditText) then <schema:creditText scope="document" xpath="/TEI/teiHeader/fileDesc/notesStmt/note[@type='citation']"/>,
      if ($coverage) then <schema:temporalCoverage scope="document" xpath="/TEI/teiHeader/profileDesc/textClass/keywords/term[@type='temporalCoverage']/date"/>,
      if ($spatialCoverage) then 
        <schema:spatialCoverage scope="document" xpath="/TEI/teiHeader/profileDesc/textClass/keywords/term[@type='spatialCoverage']/placeName" type="object">
          <dots:objectProperty name="@type" resourceId="all">schema:Place</dots:objectProperty>
          <dots:objectProperty name="name" xpath="."/>
          {
            if ($coll/TEI/teiHeader/profileDesc/textClass/keywords/term[@type='spatialCoverage']/placeName[@ref])
            then
              (
                <dots:objectProperty name="@id" xpath="let $ref := tokenize(./@ref) return $ref[1]"/>,
                <dots:objectProperty name="sameAs" xpath="subsequence(tokenize(@ref), 2)"/>
              )
          }
        </schema:spatialCoverage>,
      if ($description) then <schema:description scope="document" xpath="/TEI/teiHeader/encodingDesc/projectDesc/p"/>,
      if ($license) then <schema:license scope="document" xpath="/TEI/teiHeader/fileDesc/publicationStmt/availability/licence/@target"/> else <schema:license scope="document" resourceId="all">https://creativecommons.org/licenses/by-nc/3.0/fr/</schema:license> ,
      if ($funder) then <schema:funder scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/funder"/>,
      <schema:encoding scope="document" xpath="/TEI/@xml:id" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:MediaObject</dots:objectProperty>
        <dots:objectProperty name="encodingFormat" resourceId="all">application/tei+xml</dots:objectProperty>
        <dots:objectProperty name="contentUrl" xpath="concat('https://data.chartes.psl.eu/api/dts/document?resource=', .)"/>
      </schema:encoding>,
      <schema:encoding scope="document" xpath="/TEI/@xml:id" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:MediaObject</dots:objectProperty>
        <dots:objectProperty name="encodingFormat" resourceId="all">text/html</dots:objectProperty>
        <dots:objectProperty name="contentUrl" xpath="concat('https://data.chartes.psl.eu/api/dts/document?resource=', ., codepoints-to-string(38), 'mediaType=html', codepoints-to-string(38), 'renderer=hteiml')"/>
      </schema:encoding>,
      if ($manifestIIIF) then 
      <schema:associatedMedia scope="document" xpath="/TEI/teiHeader/fileDesc/sourceDesc/@facs" type="object">
        <dots:objectProperty name="@type" resourceId="all">schema:MediaObject</dots:objectProperty>
        <dots:objectProperty name="encodingFormat" resourceId="all">application/ld+json;profile=http://iiif.io/api/presentation/3/context.json/html</dots:objectProperty>
        <dots:objectProperty name="contentUrl" xpath="."/>    
      </schema:associatedMedia>,
      if ($subjectOf) then 
      <schema:subjectOf scope="document" source="./document.tsv" type="object">
        <dots:objectProperty name="@id" value="subjectOf" prefix="{concat($baseUri, '/elec/')}"/>
      </schema:subjectOf>,
      if ($about) then
      <schema:about scope="document" source="./document.tsv" type="object">
        <dots:objectProperty name="@id" value="about" prefix="{concat($baseUri, '/elec/')}"/>
      </schema:about>
        }
        
      <download scope="document" xpath="let $id := /TEI/@xml:id return concat('api/dts/document?resource=', $id)" prefix="{$baseUri}"/>
        
      {
      if ($manifestIIIF) then <dots:resourceIIIFManifest scope="document" xpath="//sourceDesc/@facs"/>,
      if ($shortTitle) then <dots:shortTitle scope="document" xpath="/TEI/teiHeader/fileDesc/titleStmt/title[@type='short']"/>,
      <dcat:accessURL scope="document" xpath="/TEI/@xml:id" prefix="{concat($baseUri, 'api/dts/collection?id=')}"/>
      }
    </dots:mapping>
  </dots:metadataMap>
return
  $mapping
 
  
(:  
Remarques :
- Pour schema:isBasedOn, le name risque d'être assez volumineux?!
- pour dots:resourceIIIFManifest : le lien au manifest devrait être dans //sourceDesc/msDesc/@facs (possible ?) ou //sourceDesc/bibl/@facs? (on peut avoir plusieurs sources et plusieurs manifestes dans un même doc TEI. Les @source et les @facs sont regroupés au même endroit!)
:)
    
    
    
    
    
    
    
    
    
    