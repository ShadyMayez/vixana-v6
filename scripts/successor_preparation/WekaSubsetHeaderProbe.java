import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.StringReader;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.HexFormat;
import weka.core.Attribute;
import weka.core.Instances;
import weka.core.converters.ArffLoader;

// Isolated synthetic-header diagnostic. It never computes a Vixana schema digest.
public class WekaSubsetHeaderProbe {
  private static String quote(String value) {
    if (value == null) return "null";
    StringBuilder result = new StringBuilder("\"");
    for (int i = 0; i < value.length(); i++) {
      char ch = value.charAt(i);
      if (ch == '"' || ch == '\\') result.append('\\').append(ch);
      else if (ch == '\n') result.append("\\n");
      else if (ch == '\r') result.append("\\r");
      else if (ch == '\t') result.append("\\t");
      else if (ch < 32) result.append(String.format("\\u%04x", (int) ch));
      else result.append(ch);
    }
    return result.append('"').toString();
  }

  private static String inspect(String identifier, String hex) {
    StringBuilder result = new StringBuilder("{\"fixture_id\":").append(quote(identifier));
    try {
      byte[] raw = HexFormat.of().parseHex(hex);
      String text = StandardCharsets.UTF_8.newDecoder()
          .onMalformedInput(CodingErrorAction.REPORT)
          .onUnmappableCharacter(CodingErrorAction.REPORT)
          .decode(ByteBuffer.wrap(raw)).toString();
      ArffLoader.ArffReader reader = new ArffLoader.ArffReader(new StringReader(text), 0, true);
      Instances structure = reader.getStructure();
      result.append(",\"status\":\"PARSED\",\"relation\":")
          .append(quote(structure.relationName()))
          .append(",\"attribute_count\":").append(structure.numAttributes())
          .append(",\"attributes\":[");
      for (int i = 0; i < structure.numAttributes(); i++) {
        if (i > 0) result.append(',');
        Attribute attribute = structure.attribute(i);
        result.append("{\"name\":").append(quote(attribute.name()))
            .append(",\"type\":").append(quote(Attribute.typeToString(attribute)))
            .append(",\"nominal_values\":");
        if (attribute.isNominal()) {
          result.append('[');
          for (int j = 0; j < attribute.numValues(); j++) {
            if (j > 0) result.append(',');
            result.append(quote(attribute.value(j)));
          }
          result.append(']');
        } else result.append("null");
        result.append('}');
      }
      result.append(']');
    } catch (Throwable error) {
      result.append(",\"status\":\"REJECTED\",\"error_type\":")
          .append(quote(error.getClass().getName()))
          .append(",\"message\":").append(quote(error.getMessage()));
    }
    return result.append('}').toString();
  }

  public static void main(String[] args) throws Exception {
    BufferedReader input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
    String line;
    while ((line = input.readLine()) != null) {
      int separator = line.indexOf('\t');
      if (separator < 0) continue;
      System.out.println(inspect(line.substring(0, separator), line.substring(separator + 1)));
    }
  }
}
