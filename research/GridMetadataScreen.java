import java.util.*;
import java.util.function.Function;
import java.util.stream.Stream;

/**
 * Isolated Java screening model of TrackedEntityListGrid's metadata lookup.
 * Not a DHIS2 end-to-end benchmark. Synthetic metadata only.
 */
public class GridMetadataScreen {
  record Dim(String key, boolean legend, boolean option, int type) {}
  record Meta(String label, boolean skip, int type) {}
  record Fixture(List<Dim> dimensions, List<Dim> headers, List<Dim> order, String[] columns) {
    Stream<Dim> stream() {
      return Stream.of(dimensions.stream(), headers.stream(), order.stream())
          .flatMap(Function.identity());
    }
    Meta resolve(String column) {
      boolean legend = stream().filter(Dim::legend).map(Dim::key).anyMatch(column::equals);
      boolean option = stream().filter(Dim::option).map(Dim::key).anyMatch(column::equals);
      String label = legend ? column + ".legend" : column;
      int type = stream().filter(d -> d.key().equals(label)).findFirst().map(Dim::type).orElse(0);
      return new Meta(label, legend || option, type);
    }
  }
  static Fixture fixture(int cols, int dims) {
    List<Dim> list = new ArrayList<>();
    for (int i=0;i<dims;i++) list.add(new Dim("d"+i,i%7==0,i%5==0,i%3));
    String[] names = new String[cols];
    for (int i=0;i<cols;i++) names[i]=i%9==0?"missing"+i:"d"+(i%dims);
    return new Fixture(list.subList(0,dims*3/4),list.subList(dims*3/4,dims),List.of(),names);
  }
  static long run(Fixture f, int rows, boolean candidate) {
    Meta[] metadata = candidate ? new Meta[f.columns.length] : null;
    long checksum=0;
    for (int r=0;r<rows;r++) {
      for (int c=0;c<f.columns.length;c++) {
        Meta m;
        if (candidate) {
          if (metadata[c]==null) metadata[c]=f.resolve(f.columns[c]);
          m=metadata[c];
        } else {
          m=f.resolve(f.columns[c]);
        }
        checksum += m.label().hashCode() + m.type() + (m.skip()?1:0) + r;
      }
    }
    return checksum;
  }
  static double median(long[] a) { Arrays.sort(a);return a[a.length/2]/1e6; }
  static void screen(int rows,int cols,int dims) {
    Fixture f=fixture(cols,dims);
    for (int i=0;i<3;i++) {
      if(run(f,rows,false)!=run(f,rows,true))throw new AssertionError("checksum mismatch");
    }
    long[] b=new long[5],c=new long[5];
    for(int i=0;i<5;i++){
      long t=System.nanoTime(),x,y;
      if(i%2==0){
        x=run(f,rows,false);b[i]=System.nanoTime()-t;t=System.nanoTime();
        y=run(f,rows,true);c[i]=System.nanoTime()-t;
      } else {
        y=run(f,rows,true);c[i]=System.nanoTime()-t;t=System.nanoTime();
        x=run(f,rows,false);b[i]=System.nanoTime()-t;
      }
      if(x!=y)throw new AssertionError("checksum mismatch");
    }
    System.out.printf(Locale.ROOT,"%d x %d x %d: baseline %.3f ms candidate %.3f ms, checksums match%n",rows,cols,dims,median(b),median(c));
  }
  public static void main(String[] args){
    screen(100,10,20);screen(1000,30,40);screen(5000,60,80);screen(10000,100,120);
  }
}
