<?xml version="1.0" encoding="UTF-8"?>
<xsl:transform version="2.0"
  xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
  xmlns="http://www.w3.org/1999/xhtml"
  xmlns:tei="http://www.tei-c.org/ns/1.0"
  exclude-result-prefixes="tei">
  <xsl:output method="xhtml" encoding="UTF-8" indent="no"/>
  <xsl:template match="tei:TEI">
    <article id="{@xml:id}">
      <xsl:apply-templates select="tei:text/tei:body/*"/>
    </article>
  </xsl:template>
  <xsl:template match="tei:div">
    <section id="{@xml:id}">
      <xsl:apply-templates/>
    </section>
  </xsl:template>
  <xsl:template match="tei:head">
    <h1><xsl:apply-templates/></h1>
  </xsl:template>
  <xsl:template match="tei:p">
    <p><xsl:apply-templates/></p>
  </xsl:template>
  <xsl:template match="tei:ref">
    <a href="{@target}"><xsl:apply-templates/></a>
  </xsl:template>
  <xsl:template match="tei:note">
    <span class="note" id="{@xml:id}"><xsl:apply-templates/></span>
  </xsl:template>
</xsl:transform>
